# ADR-0002: Static CloudFront site, not Lambda rendering

- Status: Accepted
- Date: 2026-11-20

## Context

The first release has to present Codified, use HTTPS on `codified.com.au`, stay inexpensive during ideation, and deploy from GitHub Actions. An example architecture used Lambda to render HTML, with DynamoDB when data was required. The preferred language is Python.

The concept page is HTML, one stylesheet, and a small script. It does not need a server to choose what to show.

## Decision

- Serve `frontend/src` from a private S3 bucket through CloudFront.
- Terminate TLS on CloudFront with an ACM certificate in us-east-1. Redirect HTTP to HTTPS. Minimum protocol TLS 1.2. CloudFront refuses a certificate created in any other region.
- Attach a response-headers policy for the content security policy and the other browser headers.
- Reuse the existing Route 53 hosted zone. Add alias records for the apex and `www`. Do not create a hosted zone.
- Create the private bucket with the site stack in ap-southeast-2. Australian visitors are served from CloudFront edges (`PriceClass_200`). A cache miss reads the Sydney bucket.
- Do not render pages with Lambda. A page view should be a CloudFront cache hit, not a function invocation.
- Use a Python Lambda, on-demand, only for `POST /api/enquiries`. That is an Event Function behind an HTTP API. Lambda Web Functions are not used: they are a Node.js HTTP server, and this site has no Node server to host.
- Do not add AWS WAF or Shield Advanced in this release. Standard Shield is included with CloudFront. A WAF web ACL has a monthly charge that dominates an idle brochure site. The enquiry route is throttled at two sustained requests per second and a burst of five.
- Keep Python for the local server, the header values, the enquiry validation, and the tests.

## Consequences

- An idle site should cost about the hosted zone that already exists, plus negligible S3, CloudFront, Lambda, and DynamoDB on-demand traffic. ACM certificates are free.
- A later page that must be personalised per visitor needs a new decision. The brochure does not have to move to Lambda for that decision to be possible.
- The origin is in Sydney. The certificate is in us-east-1, which is an AWS requirement for CloudFront and does not move the files.
- WAF and access logs are a follow-up before a production launch, not a blocker for the concept page.
