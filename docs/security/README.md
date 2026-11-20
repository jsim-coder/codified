# Security

The public site is a private S3 bucket behind CloudFront. TLS terminates on CloudFront at TLS 1.2 or newer. The content security policy is in `backend/src/codified/security_headers.py` and is copied into `infrastructure/site.yaml`. Tests fail if the two copies differ.

The enquiry function validates every field, limits the body to 12,000 bytes, and may only put an item. It does not log the brief. The API stage throttles to two requests per second with a burst of five.

There is no admin page in this release. Briefs contain personal information and are read from DynamoDB until a later decision adds an authenticated list.

WAF, Shield Advanced, and access logs are deliberately absent. See [ADR-0002](../decisions/ADR-0002-static-cloudfront.md).
