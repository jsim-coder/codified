# Codified

Public site for Codified, a technology and security practice. v0.5.0 is the live site, and it takes briefs. It runs locally and publishes to AWS with HTTPS on `codified.com.au`.

The pages are static. A visitor can leave a name, an email address, the kind of work they need, and a short brief. Organisation and phone are optional. The brief is stored in DynamoDB in Sydney. The page confirms it was saved, and an alert goes to the configured inbox. The form does not email the address the visitor typed. Project briefs for Mitigate, Atlantis Filtration, and Mystyled, and the articles, are posts in DynamoDB. An admin publishes them from the admin page.

## Open in Cursor

Open `codified.code-workspace`, or open this folder as the project root.

## Run locally

```powershell
powershell -File scripts/run-local.ps1
```

Use the URL the script prints (usually http://127.0.0.1:8000). If Windows returns WinError 10013, the script tries 8002, 8088, 8765, then 18080. Refresh the browser to see HTML and CSS changes. A local enquiry is appended to `.local/enquiries.jsonl`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests
```

`scripts/run-local.ps1` creates `.venv` on the first run. Run the tests after that, or install with `python -m pip install -e ".\backend[dev]"` first.

## Publish to AWS

The site bucket is created in **ap-southeast-2**. Visitors are served from CloudFront edge locations. The TLS certificate is created in us-east-1 because CloudFront only reads custom-domain certificates from that region. The script uses the hosted zone that already exists for `codified.com.au`. It does not register a domain and it does not create a second zone.

```powershell
powershell -File scripts/deploy-aws.ps1
```

Git for Windows is required, because the laptop script calls `scripts/deploy-site.sh`. The first run requests a certificate, waits for DNS validation, and creates CloudFront. That can take several minutes. Later runs update the same stack and files. The script prints `https://codified.com.au`.

GitHub Actions can do the same publish from the **Actions** tab, **Deploy site**, **Run workflow**. That button works after a one-time role setup:

```powershell
powershell -File scripts/bootstrap-github-oidc.ps1
```

Set the printed role ARN as the repository variable `AWS_DEPLOY_ROLE_ARN`. No access keys are stored in GitHub. Details are in `docs/operations/deploy.md`.

## Layout

| Path | Purpose |
| --- | --- |
| `frontend/src/` | Public site deployed to S3 |
| `frontend/previews/` | Local-only HTML experiments, not deployed |
| `backend/src/codified/` | Local server, enquiry validation, and security headers |
| `backend/lambda/enquiry/` | Enquiry Lambda entry point |
| `backend/tests/` | Page, enquiry, header, and template tests |
| `infrastructure/` | CloudFormation site stack and the GitHub deploy policy |
| `docs/` | Product, architecture, security, delivery, operations, and decisions |
| `scripts/` | Local run, laptop deploy, and GitHub role setup |
| `.github/workflows/` | Tests, and one-click site deploy |
| `.cursor/rules/` | Agent working rules |

## Security

See `SECURITY.md`. Do not commit secrets, credentials, or saved enquiries.
