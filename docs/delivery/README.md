# Delivery

## v0.1.0 acceptance

- The concept page states the practice, the two services, and the build / secure / manage approach, without a price, a client, or a borrowed line from another firm's site.
- Work and articles exist as pages and say they are empty.
- A valid brief is stored. An invalid brief is refused without echoing the visitor's details. A filled honeypot is not stored.
- The local server and the CloudFront policy send the same content security policy.
- The site template keeps the bucket private, redirects HTTP to HTTPS, and does not add WAF, NAT, or provisioned capacity.
- GitHub deploy uses OIDC. The workflow contains no access key.

Manual check: run the local site, submit the form, and confirm `.local/enquiries.jsonl` gained one line. On AWS, confirm one item in `codified-enquiries`, then delete the test item.

## Next increments

- Email a verified inbox when a brief is saved.
- A private way to read briefs, with authentication, before any list is on the site.
- Real example pages and articles, only after there is something to show.
- WAF and access logs before the site is treated as a production launch.

## Rollback

See [deploy.md](../operations/deploy.md). Content rolls back by publishing the previous files. The table is retained on stack delete.
