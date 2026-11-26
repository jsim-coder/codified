# Security

The public site is a private S3 bucket behind CloudFront. TLS terminates on CloudFront at TLS 1.2 or newer. The content security policy is in `backend/src/codified/security_headers.py` and is copied into `infrastructure/site.yaml`. Tests fail if the two copies differ.

The enquiry function validates every field, limits the body to 12,000 bytes, and does not log the brief. A public request may only put an enquiry, or read published articles and projects. A request with an admin token may query the `ENQUIRY` partition and update one item's note or status, and may publish, edit, or remove an article or a project. The function may not scan either table. Article pictures can be written only under `media/posts/`. Project pictures can be written only under `media/projects/`. Alert email is allowed only for the configured SES identity. The API stage throttles to two requests per second with a burst of five. Public article and project reads use a higher limit.

`/admin.html` is not indexed. Sign-in is Cognito, with self-registration off, one admin user, and an authenticator app required. The list is not a public page. See [ADR-0005](../decisions/ADR-0005-brief-alerts-and-admin.md).

WAF, Shield Advanced, and access logs are deliberately absent. See [ADR-0002](../decisions/ADR-0002-static-cloudfront.md).
