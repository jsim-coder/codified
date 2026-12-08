# ADR-0007: Projects stored as posts

- Status: Accepted
- Date: 2026-11-26

## Context

Project briefs were Markdown files in `content/projects`, rebuilt into HTML on every deploy. That has the same problem as articles: a new brief would have to be committed, and a file written only into the site bucket would be removed by the next deploy.

A project is a title, the text, and several screen snaps. The text comes first. The pictures sit underneath. The projects list uses the first picture beside the text, in the same arrangement as the articles list.

## Decision

- Store projects in the article table `codified-articles`, partition `PROJECT`, sorted by a fixed order. The same slug index is used, so an article and a project cannot share a slug. The function may query that partition. It may not scan.
- Store the pictures at `media/projects/{slug}/`, up to eight. Each picture is a one-minute presigned POST, limited to 5 MB. The upload is signed with signature version 4 for the bucket's regional address, which is the address the page is allowed to contact. A larger picture, up to 20 MB, is reduced in the browser so the upload fits. The function checks the file bytes, removes camera details such as location, and copies it to that prefix. Deploy already excludes `media/*`. One picture is the icon and one is the heading. A hidden picture stays stored and is left off the public page. An older list of keys still means the first picture is both.
- `GET /api/projects` and `GET /api/projects/{slug}` are public and omit a hidden project. The admin list is `GET /api/admin/projects`. Creating, editing, and hiding require the admin group. Hide keeps the project. A missing project returns 200 with an empty project.
- `/admin-projects.html` uses the same page as Articles: a row for each project, with Edit and Hide, then a separate editor. The projects page builds the text with `textContent`. The icon is the list picture. On the project page the text comes first, then each visible picture is shown at full size, heading first.
- Briefs already in `content/projects` are copied in by `scripts/seed-projects.py` when that slug is absent. A later edit in the admin is not overwritten.

## Consequences

- `/projects/{slug}` is rewritten to the project page, which loads that slug from the store.
- A public read is cached at CloudFront for 60 seconds. A new or edited project shows up within a minute. Admin changes are not cached.
- No new table is required, so the GitHub deploy role already allowed to write `codified-articles` can seed projects.
