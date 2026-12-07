# ADR-0004: Enquiry storage without email or an admin list

- Status: Accepted. The no-email and no-admin parts are superseded by [ADR-0005](ADR-0005-brief-alerts-and-admin.md).
- Date: 2026-11-20

## Context

The concept page has to capture a brief, in the same way Atlantis Filtration captures a booking. Atlantis also emails two inboxes and shows the bookings to a Cognito admin group. Codified does not yet have an agreed inbox, and a public admin page would need authentication before it exists.

An idle DynamoDB table on provisioned capacity still costs money. On-demand does not.

## Decision

- `POST /api/enquiries` validates the brief in `codified.enquiries` and stores one item.
- The table is `codified-enquiries`, on-demand, encrypted. Point-in-time recovery was off in this decision and is on from 4 December 2026. See [recovery.md](../operations/recovery.md). The partition key is `ENQUIRY`. The sort key is the UTC timestamp and a random id.
- The function role may `dynamodb:PutItem` on that table and nothing else.
- A non-empty honeypot field (`company_website`) returns the success message and stores nothing.
- Do not send email in this release. Do not create an SES identity, a Cognito user pool, or an admin page.
- Locally, the same validation appends JSON lines to `.local/enquiries.jsonl`. That directory is gitignored.
- Retain the table and the site bucket if the stack is deleted.

## Consequences

- A brief is saved, and nobody is emailed. Until the next increment, briefs are read from the DynamoDB console in ap-southeast-2.
- Adding an inbox is a new decision: the sender has to be verified in SES, and the function role gains `ses:SendEmail` for that identity only.
- Adding a list of briefs is a new decision: it needs authentication before the list is on the site.
- The table retains personal information. Deleting a test item is a manual DynamoDB delete. Do not copy real items into the repository.
