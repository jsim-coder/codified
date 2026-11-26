# Product

Codified is a public website for a technology and security consulting practice. v0.4.0 is the live site, and it takes briefs.

Agreed facts:

- The practice designs, builds, and hosts software on AWS. The homepage has two cards: creators and small business together, and enterprises.
- Creators and small business share one card. It covers hosting a fully featured site, or lowering the cost of a site that already exists, and integrating the website with support software so the workflow can be automated. Codified realises the design, builds it, and hosts it.
- Enterprise work is introduced as adopting AI to transform applications. The offer on the page is a development strategy and governance model, then work with the client's engineering, risk, and compliance teams.
- The homepage headline is “AI's Light Bulb Moment!”. It does not publish a savings figure.
- The homepage does not publish a price, a phone number, an email address, or a performance multiplier. The project briefs name Mitigate, Atlantis Filtration, and Mystyled, and they do not publish a price or a result figure.
- A visitor can send a brief with a name, an email address, a choice of work, and a message. Organisation and phone are optional. The visitor receives a short acknowledgement from the same address that receives the alert. The wording is `backend/src/codified/acknowledgement.txt`.
- A saved brief sends an alert to James.Renouf@gmail.com. Further alert inboxes can be added at deploy time as a comma-separated list, with no spaces. The public page does not print that address.
- `/admin.html` lists saved briefs for one signed-in admin: Sydney date, name, email, organisation, the kind of work, and whether the brief is open or complete. The admin can add a note and mark it complete. Visitors do not get an account.
- Project briefs live in `content/projects`, one Markdown file each. The projects page shows a card for Mitigate, Atlantis Filtration, and Mystyled, and each card opens its own page. A new file is the next project. The card summary stays plain text. In the rest of the brief, `**bold**` is bold, a line starting with `* ` is a bullet, a line starting with `1. ` is a numbered item, and a pipe table becomes a table. Screen snaps are image files in a folder of the same name, such as `content/projects/mystyled/01-home.png`.
- Articles live in `content/articles`. The file name starts with the date, such as `2026-11-22-a-short-note.md`. The page lists notes newest first, with the image first and the date under the title. One image can sit in a folder of the same name, and that image appears under the date on the article page. In the body, `**bold**` is bold, a line starting with `* ` is a bullet, a line starting with `1. ` is a numbered item, and a pipe table becomes a table. Until a file is added, the articles page says nothing is published yet.
- Saved briefs stay in DynamoDB. The footer links to the admin list. The list is behind Cognito, not a password in the page.

The visual reference for the long concept page was [nearform.com](https://nearform.com/). The copy, type, and colour on this site are Codified's own.
