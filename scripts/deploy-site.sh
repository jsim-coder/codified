#!/usr/bin/env bash
# Publish the static site and the enquiry function. Safe to run from GitHub Actions or Git Bash.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SITE_REGION="ap-southeast-2"
CERTIFICATE_REGION="us-east-1"
DOMAIN="${CODIFIED_DOMAIN:-codified.com.au}"
ENVIRONMENT="${CODIFIED_ENVIRONMENT:-ideation}"
NAME_PREFIX="${CODIFIED_NAME_PREFIX:-codified}"
STACK="${CODIFIED_STACK:-codified-site}"
CERTIFICATE_STACK="${CODIFIED_CERTIFICATE_STACK:-codified-certificate}"
NAME="${DOMAIN}."
case "$ENVIRONMENT" in
  ideation|test|production) ;;
  *)
    echo "CODIFIED_ENVIRONMENT must be ideation, test, or production."
    exit 1
    ;;
esac
if [[ ! "$NAME_PREFIX" =~ ^codified(-[a-z0-9]+)?$ ]]; then
  echo "CODIFIED_NAME_PREFIX must be codified, or codified- followed by letters and numbers."
  exit 1
fi
if [[ ! "$STACK" =~ ^codified-site(-[a-z0-9]+)?$ ]]; then
  echo "CODIFIED_STACK must be codified-site, or codified-site- followed by letters and numbers."
  exit 1
fi
if [[ ! "$CERTIFICATE_STACK" =~ ^codified-certificate(-[a-z0-9]+)?$ ]]; then
  echo "CODIFIED_CERTIFICATE_STACK must be codified-certificate, or codified-certificate- followed by letters and numbers."
  exit 1
fi

echo "Site bucket region is ${SITE_REGION}."
echo "CloudFront certificate region is ${CERTIFICATE_REGION}. CloudFront only reads custom-domain certificates from that region."

if ! aws sts get-caller-identity --output text >/dev/null; then
  echo "AWS credentials are not available. On a laptop, sign in first. In GitHub Actions, set AWS_DEPLOY_ROLE_ARN."
  exit 1
fi
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
SITE_BUCKET_NAME="${NAME_PREFIX}-site-${ACCOUNT}"
ARTIFACT_BUCKET="${NAME_PREFIX}-artifacts-${ACCOUNT}"

export NAME
# Prefer the project virtual environment. On Windows, python3 on PATH is often the Store alias, which exits 49.
python_runs() {
  "$1" -c "import sys" >/dev/null 2>&1
}
PYTHON_BIN=""
for candidate in "$ROOT/.venv/Scripts/python.exe" "$ROOT/.venv/bin/python"; do
  if [[ -f "$candidate" ]] && python_runs "$candidate"; then
    PYTHON_BIN="$candidate"
    break
  fi
done
if [[ -z "$PYTHON_BIN" ]]; then
  for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1 && python_runs "$candidate"; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
fi
if [[ -z "$PYTHON_BIN" ]]; then
  echo "Python is required to read the hosted zone id. From the repository root, run scripts/run-local.ps1 once to create .venv."
  exit 1
fi
ZONE_ID="$("$PYTHON_BIN" -c 'import json, os, subprocess
name = os.environ["NAME"]
raw = subprocess.check_output(["aws", "route53", "list-hosted-zones-by-name", "--dns-name", name, "--output", "json"])
zones = [z for z in json.loads(raw).get("HostedZones", []) if z.get("Name") == name and not z.get("Config", {}).get("PrivateZone")]
print(zones[0]["Id"].rsplit("/", 1)[-1] if zones else "")')"
if [[ -z "$ZONE_ID" || "$ZONE_ID" == "None" ]]; then
  echo "No public hosted zone named ${NAME} in this account. This deploy does not create a hosted zone."
  exit 1
fi

TAGS=(Application=codified Environment="${ENVIRONMENT}" Owner=codified CostAllocation=ideation)

aws cloudformation deploy \
  --region "$CERTIFICATE_REGION" \
  --stack-name "$CERTIFICATE_STACK" \
  --template-file "$ROOT/infrastructure/certificate.yaml" \
  --parameter-overrides "DomainName=${DOMAIN}" "HostedZoneId=${ZONE_ID}" "Environment=${ENVIRONMENT}" \
  --tags "${TAGS[@]}" \
  --no-fail-on-empty-changeset

CERTIFICATE_ARN="$(aws cloudformation describe-stacks \
  --region "$CERTIFICATE_REGION" \
  --stack-name "$CERTIFICATE_STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='CertificateArn'].OutputValue" \
  --output text)"
case "$CERTIFICATE_ARN" in
  arn:aws:acm:us-east-1:*) ;;
  *)
    echo "The certificate stack did not return a us-east-1 certificate ARN."
    exit 1
    ;;
esac

if ! aws s3api head-bucket --bucket "$ARTIFACT_BUCKET" --region "$SITE_REGION" >/dev/null 2>&1; then
  echo "Creating artefact bucket ${ARTIFACT_BUCKET} in ${SITE_REGION}."
  aws s3api create-bucket \
    --bucket "$ARTIFACT_BUCKET" \
    --region "$SITE_REGION" \
    --create-bucket-configuration "LocationConstraint=${SITE_REGION}" >/dev/null
  aws s3api put-public-access-block \
    --bucket "$ARTIFACT_BUCKET" \
    --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-encryption \
    --bucket "$ARTIFACT_BUCKET" \
    --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'
  aws s3api put-bucket-lifecycle-configuration \
    --bucket "$ARTIFACT_BUCKET" \
    --lifecycle-configuration '{"Rules":[{"ID":"expire-packages","Status":"Enabled","Filter":{"Prefix":"lambda/"},"Expiration":{"Days":30}}]}'
  aws s3api put-bucket-tagging \
    --bucket "$ARTIFACT_BUCKET" \
    --tagging "TagSet=[{Key=Application,Value=codified},{Key=Environment,Value=${ENVIRONMENT}},{Key=Owner,Value=codified},{Key=CostAllocation,Value=ideation}]"
fi

BUILD="$ROOT/build/enquiry-lambda"
rm -rf "$BUILD"
mkdir -p "$BUILD"
cp "$ROOT/backend/lambda/enquiry/enquiry_handler.py" "$BUILD/enquiry_handler.py"
cp "$ROOT/backend/src/codified/enquiries.py" "$BUILD/enquiries.py"
cp "$ROOT/backend/src/codified/posts.py" "$BUILD/posts.py"
cp "$ROOT/backend/src/codified/prose.py" "$BUILD/prose.py"
cp "$ROOT/backend/src/codified/project_posts.py" "$BUILD/project_posts.py"
cp "$ROOT/backend/src/codified/acknowledgement.txt" "$BUILD/acknowledgement.txt"
PACKAGED="$ROOT/build/site.packaged.yaml"
aws cloudformation package \
  --region "$SITE_REGION" \
  --template-file "$ROOT/infrastructure/site.yaml" \
  --s3-bucket "$ARTIFACT_BUCKET" \
  --s3-prefix lambda \
  --output-template-file "$PACKAGED"

NOTIFY="${CODIFIED_ENQUIRY_NOTIFY_EMAIL:-}"
NOTIFY_OVERRIDE=()
if [[ -n "$NOTIFY" ]]; then
  NOTIFY_OVERRIDE=("NotifyEmail=${NOTIFY}")
fi

aws cloudformation deploy \
  --region "$SITE_REGION" \
  --stack-name "$STACK" \
  --template-file "$PACKAGED" \
  --parameter-overrides "DomainName=${DOMAIN}" "HostedZoneId=${ZONE_ID}" "Environment=${ENVIRONMENT}" "NamePrefix=${NAME_PREFIX}" "CertificateArn=${CERTIFICATE_ARN}" "${NOTIFY_OVERRIDE[@]}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --tags "${TAGS[@]}" \
  --no-fail-on-empty-changeset

output() {
  aws cloudformation describe-stacks \
    --region "$SITE_REGION" \
    --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='${1}'].OutputValue" \
    --output text
}

BUCKET="$(output BucketName)"
DISTRIBUTION="$(output DistributionId)"
SITE_URL="$(output SiteUrl)"

case "$BUCKET" in
  "${NAME_PREFIX}-site-"*) ;;
  *)
    echo "Refusing to upload. Unexpected bucket name."
    exit 1
    ;;
esac
if [[ "$BUCKET" != "$SITE_BUCKET_NAME" ]]; then
  echo "Refusing to upload. Bucket ${BUCKET} is not ${SITE_BUCKET_NAME}."
  exit 1
fi

ADMIN_DOMAIN="$(output AdminHostedUiDomain)"
ADMIN_CLIENT="$(output AdminUserPoolClientId)"
case "$ADMIN_DOMAIN" in
  *[!A-Za-z0-9.-]*) echo "Admin sign-in domain was not a hostname."; exit 1 ;;
esac
case "$ADMIN_CLIENT" in
  *[!A-Za-z0-9]*) echo "Admin client id was not expected."; exit 1 ;;
esac
mkdir -p "$ROOT/build"
printf 'window.CODIFIED_ADMIN = { domain: "%s", clientId: "%s" };\n' "$ADMIN_DOMAIN" "$ADMIN_CLIENT" > "$ROOT/build/admin-config.js"

aws s3 sync "$ROOT/frontend/src" "s3://${BUCKET}" \
  --region "$SITE_REGION" \
  --delete \
  --exclude "media/*" \
  --cache-control "public, max-age=300"

while IFS= read -r page; do
  rel="${page#"$ROOT/frontend/src/"}"
  aws s3 cp "$page" "s3://${BUCKET}/${rel}" \
    --region "$SITE_REGION" \
    --cache-control "no-cache" \
    --content-type "text/html; charset=utf-8"
done < <(find "$ROOT/frontend/src" -name '*.html' -type f)

aws s3 cp "$ROOT/build/admin-config.js" "s3://${BUCKET}/js/admin-config.js" \
  --region "$SITE_REGION" \
  --cache-control "no-cache" \
  --content-type "text/javascript; charset=utf-8"

ADMIN_POOL="$(output AdminUserPoolId)"
# The Windows AWS CLI cannot read a Git Bash path that contains spaces.
LOGIN_STAGE="${TMPDIR:-/tmp}/codified-admin-login"
rm -rf "$LOGIN_STAGE"
mkdir -p "$LOGIN_STAGE"
cp "$ROOT/infrastructure/admin-login.css" "$LOGIN_STAGE/admin-login.css"
cp "$ROOT/frontend/src/logo.png" "$LOGIN_STAGE/logo.png"
if command -v cygpath >/dev/null 2>&1; then
  CSS_FILE="$(cygpath -w "$LOGIN_STAGE/admin-login.css")"
  LOGO_FILE="$(cygpath -w "$LOGIN_STAGE/logo.png")"
else
  CSS_FILE="$LOGIN_STAGE/admin-login.css"
  LOGO_FILE="$LOGIN_STAGE/logo.png"
fi
aws cognito-idp set-ui-customization \
  --region "$SITE_REGION" \
  --user-pool-id "$ADMIN_POOL" \
  --client-id "$ADMIN_CLIENT" \
  --css "file://${CSS_FILE}" \
  --image-file "fileb://${LOGO_FILE}"

ARTICLE_TABLE="$(output ArticleTableName)"
SITE_BUCKET="$SITE_BUCKET_NAME" ARTICLE_TABLE="$ARTICLE_TABLE" "$PYTHON_BIN" "$ROOT/scripts/seed-posts.py"
SITE_BUCKET="$SITE_BUCKET_NAME" ARTICLE_TABLE="$ARTICLE_TABLE" "$PYTHON_BIN" "$ROOT/scripts/seed-projects.py"

aws cloudfront create-invalidation \
  --distribution-id "$DISTRIBUTION" \
  --paths "/*" \
  --output text >/dev/null

echo "Published ${SITE_URL}"
echo "CloudFront hostname: https://$(output DistributionDomainName)"
echo "Briefs are in DynamoDB table $(output EnquiryTableName) in ${SITE_REGION}."
echo "Alerts go to the template address unless CODIFIED_ENQUIRY_NOTIFY_EMAIL replaces it. The first address is the sender and must be verified in Amazon SES. Cognito emails the admin a temporary password."
