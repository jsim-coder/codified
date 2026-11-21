# Product

Codified is a public website for a technology and security consulting practice. v0.2.0 is the live site, and it takes briefs.

Agreed facts:

- The practice designs, builds, and hosts software on AWS. The homepage has two cards: creators and small business together, and enterprises.
- Creators and small business share one card. It covers hosting a fully featured site or rehosting an existing one, and integrating the website with support software so the workflow can be automated. Codified hosts the design, builds the integration, and hosts the automation.
- Enterprise work is introduced as using AI to transform applications fast. The offer on the page is still a working model, then the client's engineers move it into their environment, or Codified keeps it.
- The homepage headline is “AI's Light Bulb Moment!”. It does not publish a savings figure.
- The page does not publish a price, a phone number, an email address, a client name, a case study, or a performance multiplier.
- A visitor can send a brief with a name, an email address, a choice of work, and a message. Organisation and phone are optional. The visitor receives a short acknowledgement from the same address that receives the alert. The wording is `backend/src/codified/acknowledgement.txt`.
- A saved brief sends an alert to James.Renouf@gmail.com. Further alert inboxes can be added at deploy time as a comma-separated list, with no spaces. The public page does not print that address.
- `/admin.html` lists saved briefs for one signed-in admin: Sydney date, name, email, organisation, the kind of work, and whether the brief is open or complete. The admin can add a note and mark it complete. Visitors do not get an account.
- Example work and articles are separate pages. Both say they are empty.
- Saved briefs stay in DynamoDB. The footer links to the admin list. The list is behind Cognito, not a password in the page.

The visual reference for the long concept page was [nearform.com](https://nearform.com/). The copy, type, and colour on this site are Codified's own.
