# ADR-0005: Brief alerts and an authenticated admin list

- Status: Accepted
- Date: 2026-11-21

## Context

Saved briefs need a notice when one arrives, and a place to read them later. [ADR-0004](ADR-0004-enquiry-storage.md) stored the brief and left both of those for a later decision. Atlantis Filtration already does this with Amazon SES and a Cognito admin group. That is the pattern to follow. Codified has one agreed inbox, the address already verified for SES in this account. It does not have a second business inbox.

The public page still does not print an email address. The admin list holds personal information, so it cannot be a public page or a password written into the HTML.

## Decision

- Keep the table `codified-enquiries`. A new brief is still one item, now with status `open` and an empty note list. The public form cannot set either.
- Email a plain-text alert with Amazon SES in ap-southeast-2. The default recipient is `James.Renouf@gmail.com`. That address is also the sender. Further inboxes can be added as a comma-separated `NotifyEmail` value with no spaces, or through `CODIFIED_ENQUIRY_NOTIFY_EMAIL` at deploy time. The CloudFormation template does not create an SES identity for the first address, because that identity already exists. A second address, when set, gets an identity. The function may `ses:SendEmail` from that sender to the alert inboxes and to the visitor. It may not send from any other address. If the list is blank, or SES rejects a send, the brief is still saved and the visitor still sees success. The visitor also receives a short acknowledgement from that same sender. The subject and message are `backend/src/codified/acknowledgement.txt`. `{name}` is replaced with the name on the brief. A rejected acknowledgement does not change the saved brief or the success message. Marking a brief complete adds a timestamped note, "Marked complete.", once.
- Serve `/admin.html` on the same site. The footer links to it. The page is not indexed. Sign-in is an Amazon Cognito user pool in ap-southeast-2. Self-registration is off. There is one group, `admin`, and one user, `james.renouf@gmail.com`. The pool treats usernames as case insensitive. Cognito emails that address a temporary password. The first sign-in sets a new password and an authenticator app. The app client has no secret. The browser uses the authorization code flow with PKCE and keeps the ID token in `sessionStorage` for that tab only.
- `GET /api/enquiries` and `POST /api/enquiries/update` use the HTTP API JWT authorizer. The function also checks that `cognito:groups` contains `admin`. A rejected caller gets 401, never 403, because CloudFront would otherwise replace the response with the HTML 404 page.
- The list is a DynamoDB query on partition key `ENQUIRY`, newest first, up to 100 rows. The function may put, query, get, and update. It may not scan. A signed-in admin can add a note and mark the brief complete, or reopen it. Notes stay on the same item, up to 20.
- The local server returns the same list from `.local/enquiries.jsonl` without a login, because that process only listens on `127.0.0.1`. The live list does not.

## Consequences

- Deploy creates the user pool and emails the temporary password. Alerts use the SES identity that is already verified. Production sending for transactional mail is enabled in ap-southeast-2, so the acknowledgement can go to the address on the brief. A new alert inbox still has to be verified before it can be used as a sender.
- The laptop identity needs the Cognito and SES actions in `infrastructure/github-deploy-policy.json` before this stack can update. The policy file is not the policy attached to the user until that policy is replaced.
- The content security policy allows the browser to call the Cognito hosted sign-in host. It still does not allow inline script.
