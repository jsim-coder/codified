# ADR-0006: Articles stored as posts

- Status: Accepted
- Date: 2026-11-26

## Context

Articles were Markdown files in `content/articles`, rebuilt into HTML on every deploy. Publishing from the site would have meant committing those files back to GitHub. Deploy also copies `frontend/src` into the site bucket with `--delete`, so a file written only into that bucket would disappear on the next deploy.

An article here is the same shape as a post: a title, the text, and one picture. A signed-in admin publishes it. Visitors do not get an account.

## Decision

- Store the title, text, and picture key in DynamoDB table `codified-articles`, partition `POST`, sorted by the publish time. One slug index finds a single article. The function may query, get, put, update, and delete. It may not scan.
- Store the picture at `media/posts/` in the site bucket. Deploy excludes `media/*` from the sync delete. The bucket stays private. CloudFront reads the picture with the existing origin access control.
- `GET /api/posts` and `GET /api/posts/{slug}` are public. Creating, editing, and removing require the admin group. A missing article returns 200 with an empty article, not 404, because CloudFront replaces 404 with the HTML error page.
- The articles page builds the text with `textContent` from blocks. Raw HTML in an article is shown as text.
- Notes already in `content/articles` are copied in by `scripts/seed-posts.py` when that slug is absent. A later edit in the admin is not overwritten.

## Consequences

- The GitHub deploy role must be allowed to create the table and the CloudFront rewrite function, and to write the seed items. Re-run the bootstrap script before the next GitHub deploy.
- Old article addresses such as `/articles/light-bulb.html` are rewritten to the article page, which loads that slug from the store.
- The public read is not cached. A new post shows up on the next page load, and each view calls the API.
