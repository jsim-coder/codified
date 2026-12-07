# Product

Codified is a public website for a technology and security consulting practice. v0.5.0 is the live site, and it takes briefs.

Agreed facts:

- The practice designs, builds, and hosts software on AWS. The homepage has two cards: creators and small business together, and enterprises.
- Creators and small business share one card. It covers hosting a fully featured site, or lowering the cost of a site that already exists, and integrating the website with support software so the workflow can be automated. Codified realises the design, builds it, and hosts it.
- Enterprise work is introduced as adopting AI to transform applications. The offer on the page is a development strategy and governance model, then work with the client's engineering, risk, and compliance teams.
- The homepage headline is “AI's Light Bulb Moment!”. It does not publish a savings figure.
- The homepage does not publish a price, a phone number, an email address, or a performance multiplier. The project briefs name Mitigate, Atlantis Filtration, and Mystyled, and they do not publish a price or a result figure.
- A visitor can send a brief with a name, an email address, a choice of work, and a message. Organisation and phone are optional. The page confirms the brief was saved. The configured inbox receives the alert. The form does not email the address the visitor typed.
- A saved brief sends an alert to James.Renouf@gmail.com. Further alert inboxes can be added at deploy time as a comma-separated list, with no spaces. The public page does not print that address.
- `/admin.html` lists saved briefs for one signed-in admin: Sydney date, name, email, organisation, the kind of work, and whether the brief is open or complete. The admin can add a note and mark it complete. Visitors do not get an account.
- Projects are posts: a title, the text, and any number of screen snaps. The text uses the same marks as an article. The projects page shows the first picture beside the text. The project page shows the text first, then each screen snap at full size, one after another. A signed-in admin adds them from `/admin.html`. Briefs already in `content/projects` are copied into the same DynamoDB table as articles, under a separate partition, when the slug is not there yet. Visitors do not get an account.
- Articles are posts: a title, the text, and up to eight pictures. The first picture is the thumbnail in the admin list and the image at the top of the article. Further pictures sit under the text. A signed-in admin publishes them from `/admin-articles.html`. The articles page reads them from DynamoDB, newest first. Pictures are stored under `media/posts/` in the site bucket. Notes already in `content/articles` are copied into that table when the slug is not there yet. Visitors do not get an account.
- Saved briefs stay in DynamoDB. The footer links to the admin list. The list is behind Cognito, not a password in the page.

The visual reference for the long concept page was [nearform.com](https://nearform.com/). The copy, type, and colour on this site are Codified's own.
