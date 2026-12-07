# ADR-0007: Projects stored as posts

- Status: Accepted
- Date: 2026-11-26

## Context

Project briefs were Markdown files in `content/projects`, rebuilt into HTML on every deploy. That has the same problem as articles: a new brief would have to be committed, and a file written only into the site bucket would be removed by the next deploy.

A project is a title, the text, and several screen snaps. The text comes first. The pictures sit underneath. The projects list uses the first picture beside the text, in the same arrangement as the articles list.

## Decision

- Store projects in the article table `codified-articles`, partition `PROJECT`, sorted by a fixed order. The same slug index is used, so an article and a project cannot share a slug. The function may query that partition. It may not scan.
- Store the pictures at `media/projects/{slug}/`, in the order they were uploaded, up to eight. Each picture is a one-minute presigned POST, limited to 2 MB, then checked and copied to that prefix. Deploy already excludes `media/*`.
- `GET /api/projects` and `GET /api/projects/{slug}` are public. Creating, editing, and removing require the admin group. A missing project returns 200 with an empty project.
- The projects page builds the text with `textContent`. The first picture is the list picture. On the project page the text comes first, then each picture is shown at full size, one after another.
- Briefs already in `content/projects` are copied in by `scripts/seed-projects.py` when that slug is absent. A later edit in the admin is not overwritten.

## Consequences

- `/projects/{slug}` is rewritten to the project page, which loads that slug from the store.
- A public read is cached at CloudFront for 60 seconds. A new or edited project shows up within a minute. Admin changes are not cached.
- No new table is required, so the GitHub deploy role already allowed to write `codified-articles` can seed projects.
