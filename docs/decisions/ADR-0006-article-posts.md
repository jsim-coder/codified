# ADR-0006: Articles stored as posts

- Status: Accepted
- Date: 2026-11-26

## Context

Articles were Markdown files in `content/articles`, rebuilt into HTML on every deploy. Publishing from the site would have meant committing those files back to GitHub. Deploy also copies `frontend/src` into the site bucket with `--delete`, so a file written only into that bucket would disappear on the next deploy.

An article here is a title, the text, and up to eight pictures. The first picture is the thumbnail in the admin list and the image at the top. Further pictures sit under the text. A signed-in admin publishes it from `/admin-articles.html`. Visitors do not get an account.

## Decision

- Store the title, text, and picture keys in DynamoDB table `codified-articles`, partition `POST`, sorted by the publish time. One slug index finds a single article. The function may query, get, put, update, and delete. It may not scan.
- Store pictures at `media/posts/` in the site bucket. An older article may still have one key, `media/posts/{slug}.ext`. A newer article stores up to eight keys, and the first is the thumbnail and the image at the top. An admin uploads each picture with a one-minute presigned POST, limited to 2 MB and to JPEG, PNG, or WebP. The function reads the object, checks the file bytes, and copies it under the article. Deploy excludes `media/*` from the sync delete. The bucket stays private. CloudFront reads a published picture with the existing origin access control and cannot read `media/incoming/`.
- Briefs stay on `/admin.html`. Articles are on `/admin-articles.html`. The header links the two. The article list is one row per article, with the first picture as a thumbnail. It reads `GET /api/admin/posts`, which is not on the public cache. The public articles page still uses the cached `GET /api/posts`. Sign-in still returns to `/admin.html`.
- `GET /api/posts` and `GET /api/posts/{slug}` are public. Creating, editing, and removing require the admin group. A missing article returns 200 with an empty article, not 404, because CloudFront replaces 404 with the HTML error page.
- The articles page builds the text with `textContent` from blocks. Raw HTML in an article is shown as text.
- Notes already in `content/articles` are copied in by `scripts/seed-posts.py` when that slug is absent. A later edit in the admin is not overwritten.

## Consequences

- The GitHub deploy role must be allowed to create the table and the CloudFront rewrite function, and to write the seed items. Re-run the bootstrap script before the next GitHub deploy.
- Old article addresses such as `/articles/light-bulb.html` are rewritten to the article page, which loads that slug from the store.
- A public read is cached at CloudFront for 60 seconds. A new or edited post shows up within a minute. Admin changes are not cached.
