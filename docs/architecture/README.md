# Architecture

v0.6.0 is a static site plus one enquiry endpoint. The browser loads HTML, stylesheets, a small script, a favicon, and the font stylesheet. An enquiry is the only request a visitor posts. An admin, after signing in, can read and update that list.

Use **static files on CloudFront** for the pages, and **Event Functions on-demand** for the enquiry. Python is the backend language. Lambda Web Functions do not fit: they run Node.js HTTP servers, and this site does not need a server to render HTML. Rendering every page view in Lambda would add a cold start and a charge on traffic that is otherwise a cache hit.

## Local runtime

`scripts/run-local.ps1` serves `frontend/src` on `127.0.0.1`. The Python process adds the same security headers CloudFront sends in production. `POST /api/enquiries` uses the same validation as the Lambda and appends the enquiry to `.local/enquiries.jsonl` (or `CODIFIED_ENQUIRY_FILE`). On this computer, `GET /api/enquiries` and `POST /api/enquiries/update` use that file without a login. The local server does not create AWS resources and it does not send email.

## Hosted runtime

```text
Route 53 (existing zone)
    alias A and AAAA
        CloudFront  HTTPS, TLS 1.2, security headers
            private S3 bucket          HTML, CSS, favicon, script
            HTTP API  /api/*           Python Lambda in ap-southeast-2
                                           POST  DynamoDB PutItem, then SES alert
                                           GET and update  Cognito admin only
                                           GET /api/posts  public
                                           POST /api/posts  Cognito admin only
```

- The bucket blocks public access. CloudFront reads site files with origin access control. Objects under `lambda/` are denied to CloudFront.
- Lambda packages are uploaded to a separate private bucket, `codified-artifacts-<account-id>`, so the first deploy does not need the site bucket to exist already. Packages in that bucket expire after 30 days.
- The site bucket, the enquiry function, the HTTP API, and the table are in ap-southeast-2. The certificate is in us-east-1 because CloudFront only accepts custom-domain certificates from that region. CloudFront itself is global and Sydney is in the price class.
- Visitors in Australia are served from CloudFront edge locations. `PriceClass_200` includes Australia.
- `GET /api/posts` and `GET /api/projects`, including one slug, are cached at CloudFront for 60 seconds. Other `/api/*` requests are not cached.
- `www` and the apex name share one distribution.
- Missing site objects return the branded 404 page. S3 often answers 403 for a missing key when listing is denied, so both 403 and 404 are mapped to that page. The enquiry function returns 400, 413, 200, 201, or 500 so that mapping does not replace an API error with the 404 page.
- The brochure is not rendered by Lambda. See [ADR-0002](../decisions/ADR-0002-static-cloudfront.md) and [ADR-0004](../decisions/ADR-0004-enquiry-storage.md).

## Repository map

```text
codified/
  frontend/src/                 Public pages, stylesheet, and the enquiry script
  content/projects/             Existing briefs, copied into the content table when missing
  content/articles/             Existing notes, copied into the content table when missing
  backend/src/codified/         Local server, enquiry validation, header values
  backend/lambda/enquiry/       Lambda entry point, packaged at deploy time
  backend/tests/
  infrastructure/site.yaml          ap-southeast-2 bucket, CloudFront, DNS, enquiry API
  infrastructure/certificate.yaml   us-east-1 CloudFront certificate
  infrastructure/github-deploy-policy.json
  scripts/run-local.ps1
  scripts/deploy-aws.ps1
  scripts/deploy-site.sh
  scripts/bootstrap-github-oidc.ps1
  .github/workflows/deploy-site.yml
```

## Boundaries

- Browser-facing markup and styles belong in `frontend/src/`.
- Header values used by the local server belong in `backend/src/codified/security_headers.py` and must match `infrastructure/site.yaml`.
- Enquiry validation belongs in `backend/src/codified/enquiries.py`. The deploy script copies that file into the deployment zip. The function does not render the brochure.
