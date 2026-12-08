# Delivery

## v0.6.0

Picture uploads use the Sydney storage address, so adding a picture no longer blocks an article or project save. Cancel leaves an edit unsaved, and the editor uses more of a wide screen.

## v0.5.0 acceptance

- The concept page states the practice, the two services, and the build / secure / manage approach, without a price, a client, or a borrowed line from another firm's site.
- Projects and articles are posts in DynamoDB. The projects page lists Mitigate, Atlantis Filtration, and Mystyled with the first picture beside the text. The articles page lists notes newest first. `/admin.html` is the sign-in page. A signed-in admin opens briefs, articles, and projects from there.
- A valid brief is stored. An invalid brief is refused without echoing the visitor's details. A filled honeypot is not stored.
- The local server and the CloudFront policy send the same content security policy.
- The site template keeps the bucket private, redirects HTTP to HTTPS, and does not add WAF, NAT, or provisioned capacity.
- GitHub deploy uses OIDC. The workflow contains no access key.

Manual check: run the local site, submit the form, and confirm `.local/enquiries.jsonl` gained one line. Open `/admin.html` on that same computer and confirm the brief is listed. On AWS, confirm one item in `codified-enquiries` and one alert email, then delete the test item. Sign in at `/admin.html` and confirm the same brief is there.

## Alerts and the admin list

- A valid brief is stored and, when an inbox is configured, an alert is sent to that inbox. The public form does not email the address the visitor typed. A failed email still leaves the brief saved. A filled honeypot is not stored and is not emailed.
- Marking a brief complete records one timestamped note. Marking it complete again does not add a second copy.
- The live list and any note or status change require an admin token. The public form cannot set a status or a note.
- `/admin.html` is not indexed, and the page does not print the alert inbox.

## Next increments

- Further projects and articles are posted by the admin.
- WAF before the site is treated as a production launch. Access logs are turned on with `scripts/setup-hits.py`.

## Rollback

See [deploy.md](../operations/deploy.md) and [recovery.md](../operations/recovery.md). Content rolls back by publishing the previous files. The bucket and the tables are retained on stack delete. Old picture versions are kept for 30 days. Table items can be restored for 35 days.
