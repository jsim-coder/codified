# ADR-0006: Articles stored as posts

- Status: Accepted
- Date: 2026-11-26

## Context

Articles were Markdown files in `content/articles`, rebuilt into HTML on every deploy. Publishing from the site would have meant committing those files back to GitHub. Deploy also copies `frontend/src` into the site bucket with `--delete`, so a file written only into that bucket would disappear on the next deploy.

An article here is a title, the text, and up to eight pictures. One picture can be the icon and one can be the heading. A hidden picture stays stored. Further visible pictures sit under the text. A signed-in admin publishes it from `/admin-articles.html`. Hiding an article leaves it stored and takes it off the public site. Visitors do not get an account.

## Decision

- Store the title, text, and picture keys in DynamoDB table `codified-articles`, partition `POST`, sorted by the publish time. One slug index finds a single article. The function may query, get, put, update, and delete. It may not scan.
- Store pictures at `media/posts/` in the site bucket. An older article may still have one key, `media/posts/{slug}.ext`. A newer article stores up to eight pictures. One can be the icon and one can be the heading. A hidden picture is kept and left off the public page. An admin uploads each picture with a one-minute presigned POST, limited to 5 MB and to JPEG, PNG, or WebP. The upload is signed with signature version 4 for the bucket's regional address, which is the address the page is allowed to contact. A larger picture, up to 20 MB, is reduced in the browser so the upload fits. The function reads the object, checks the file bytes, removes camera details such as location, and copies it under the article. Deploy excludes `media/*` from the sync delete. The bucket stays private. CloudFront reads a published picture with the existing origin access control and cannot read `media/incoming/`.
- `/admin.html` is the sign-in page. After sign-in it links to Briefs, Articles, and Projects. Those are `/admin-briefs.html`, `/admin-articles.html`, and `/admin-projects.html`. The article list is one row per article, with Edit and Hide. Hide keeps the article and takes it off the public site. The list reads `GET /api/admin/posts`, which is not on the public cache. The public articles page still uses the cached `GET /api/posts`. Sign-in still returns to `/admin.html`.
- `GET /api/posts` and `GET /api/posts/{slug}` are public. A hidden article is left out of both. Creating, editing, and hiding require the admin group. A missing article returns 200 with an empty article, not 404, because CloudFront replaces 404 with the HTML error page.
- The articles page builds the text with `textContent` from blocks. Raw HTML in an article is shown as text.
- Notes already in `content/articles` are copied in by `scripts/seed-posts.py` when that slug is absent. A later edit in the admin is not overwritten.

## Consequences

- The GitHub deploy role must be allowed to create the table and the CloudFront rewrite function, and to write the seed items. Re-run the bootstrap script before the next GitHub deploy.
- Old article addresses such as `/articles/light-bulb.html` are rewritten to the article page, which loads that slug from the store.
- A public read is cached at CloudFront for 60 seconds. A new or edited post shows up within a minute. Admin changes are not cached.
