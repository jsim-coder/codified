# Deploy

The site stack is `codified-site` in **ap-southeast-2**. That stack creates the private bucket, CloudFront distribution, DNS aliases, the enquiry function, and the enquiry table. The certificate stack is `codified-certificate` in us-east-1, because CloudFront only accepts custom-domain certificates from that region. The public hosted zone for `codified.com.au` must already exist in the same account. The scripts look it up. They do not create a zone, and they do not change the domain registration nameservers.

## Cost

While traffic is low, the bill should be the hosted zone you already pay for, plus a few cents of S3 and CloudFront after the free tier. ACM certificates are free. The enquiry table is on-demand, so an idle table is not charged for reads or writes. Point-in-time recovery follows the size of the two tables. Lambda is charged per request after its free tier. The function is 256 MB and is not provisioned. Cognito has no charge for this size of user pool. SES charges for each alert after the free tier. WAF and NAT are not part of this stack. Each deploy sends one CloudFront invalidation. The first 1,000 invalidation paths in a month are free.

## Where a brief goes

Submit one enquiry with a clearly fake name and an email address you can open. Confirm the item in `codified-enquiries`, and confirm the alert arrives at the configured inbox. The public form does not email that visitor address. The page tells the visitor the brief was saved. The partition key is `ENQUIRY`. Then delete that item. Open `/admin.html`, sign in, and confirm the same brief is listed. If more than 100 briefs are stored, **Older briefs** loads the next page. Cognito emails the admin a temporary password the first time the user pool is created. The form button returns to normal after the reply, whether the brief was saved or not.

## From this laptop

1. Install the AWS CLI, Git for Windows, and Python 3.11 or newer.
2. Sign in so `aws sts get-caller-identity` succeeds in the account that owns the hosted zone. The identity needs permission to create this stack. An administrator identity is enough for the first ideation deploy. A tighter policy is the rendered form of `infrastructure/github-deploy-policy.json`.
3. From the repository root:

```powershell
powershell -File scripts/deploy-aws.ps1
```

4. Open the CloudFront hostname the script prints. Then open `https://codified.com.au` once the alias has propagated.

Set `CODIFIED_DOMAIN` only if the page should be published on a different name that already has a public hosted zone.

## One-click GitHub deploy

1. With an identity that can create IAM roles, run:

```powershell
powershell -File scripts/bootstrap-github-oidc.ps1
```

2. In GitHub, open **Settings → Secrets and variables → Actions → Variables**.
3. Create `AWS_DEPLOY_ROLE_ARN` with the role ARN the script prints.
4. Open **Actions → Deploy site → Run workflow** on `main`.

A push to `main` that changes `frontend/`, the enquiry function, `infrastructure/site.yaml`, or the deploy workflow also publishes. The role trust policy allows only `refs/heads/main` on the GitHub repository named by `origin`. No access key is created.

If `AWS_DEPLOY_ROLE_ARN` is missing, the workflow stops before it calls AWS and prints the bootstrap command.

## Articles

`/admin.html` asks the admin to sign in. After sign-in it links to Briefs, Articles, and Projects. An admin posts an article from `/admin-articles.html`. The article list is a row for each article, with Edit and Hide. Hide keeps the article and takes it off the public site. **New article** opens the form. **Cancel** leaves the form without saving. **Add pictures** accepts up to eight JPEG, PNG, or WebP pictures. Each stored picture is at most 5 MB. A larger picture, up to 20 MB, is reduced to fit, and camera details such as location are removed before it is stored. Each picture can be the icon, the heading, or hidden. A hidden picture stays stored. The heading is the image under the title. Further visible pictures sit under the text. The text and title are stored in DynamoDB table `codified-articles`. Pictures are stored at `media/posts/` in the site bucket. Deploy syncs the site with `--delete` and excludes `media/*`, so a later deploy does not remove pictures. The public page can take a minute to show a new article. The admin list reads an uncached list, so it updates at once.

`scripts/seed-posts.py` copies each note in `content/articles` into that table when the slug is not already there. Deploy runs it. A second run leaves an article the admin has edited.

A project uses the same table, partition `PROJECT`. `/admin-projects.html` matches the articles page: a row for each project, with Edit and Hide, **Cancel** to leave without saving, and **Add pictures**. Each picture can be the icon, the heading, or hidden. Hide keeps the project or picture and takes it off the public site. The pictures are stored at `media/projects/`. The projects page shows the icon beside the text. The project page shows the text first, then each visible picture at full size, heading first. `scripts/seed-projects.py` copies each brief in `content/projects` when the slug is not already there. Deploy runs it. A second run leaves a project the admin has edited.

The articles page and `/articles/{slug}` read `GET /api/posts`. Publishing, editing, and removing require the admin sign-in. A missing article is not a 404 from the API, because CloudFront would replace that with the HTML 404 page.

The GitHub deploy role needs the article-table and CloudFront function permissions in `infrastructure/github-deploy-policy.json`. Re-run `scripts/bootstrap-github-oidc.ps1` before the next GitHub deploy so the live role matches.

## Hit analytics

`scripts/setup-hits.py` sends CloudFront standard access logs for the live distribution to a private bucket, `codified-hits-<account-id>`, in Sydney. The files are Parquet, partitioned by distribution and hour. Run it with the project virtual environment after the site stack exists. Running it again leaves a matching bucket, delivery, and table as they are.

The recorded fields are the time, visitor address, method, host, path, status, referrer, user agent, query string, country, and cache result. Cookies are not recorded. Country is the `c-country` log field. City is not a standard log field, so the script does not add a CloudFront function or change the distribution. A later site deploy does not remove this delivery.

Objects under `hits/` and `athena-results/` expire after 90 days. Set `CODIFIED_HITS_RETENTION_DAYS` to keep them for a different number of days. The bucket stays private. Visitor addresses are in the log files and are not written to the site.

The Athena table is `codified_hits.hits` in ap-southeast-2, in the workgroup `codified-hits`. The script prints a query that counts `.html` and `/` hits by `utm_source`, referrer, and country. Open Athena in Sydney, select that workgroup, and run the query. Logs can take a few minutes to appear, and a logging change can take up to 12 hours.

CloudFront does not charge for turning standard logs on. The bucket and the Parquet conversion are billed by AWS. Empty `codified-hits-<account-id>` and delete it if you want the logs gone. Delete the delivery in the CloudFront console first, or the bucket policy will keep allowing delivery.

## Another environment

The live deploy uses stack `codified-site`, certificate stack `codified-certificate`, name prefix `codified`, domain `codified.com.au`, and environment `ideation`. Set `CODIFIED_STACK`, `CODIFIED_CERTIFICATE_STACK`, `CODIFIED_NAME_PREFIX`, `CODIFIED_DOMAIN`, and `CODIFIED_ENVIRONMENT` to publish a second copy. `CODIFIED_ENVIRONMENT` is `ideation`, `test`, or `production`. The name prefix is `codified` or `codified-` plus letters and numbers, for example `codified-test`. The domain must already have its own public hosted zone. A second stack on `codified.com.au` would replace the live aliases, so use a different domain. Re-run `scripts/bootstrap-github-oidc.ps1` after a policy change so the deploy role matches `infrastructure/github-deploy-policy.json`. That role can create a `codified-site-` stack and a `codified-` name prefix. It cannot delete the bucket, the tables, the enquiry function, or the enquiry role.

## Rollback

Restoring a picture, a table item, or an admin authenticator is in [recovery.md](recovery.md).

- Content: check out the previous page, run `scripts/deploy-aws.ps1` again, and wait for the invalidation.
- Hosting: delete `codified-site` in ap-southeast-2, then `codified-certificate` in us-east-1. The bucket and the enquiries table are retained so a stack delete does not throw away saved briefs or fail on leftover files. Empty and delete `codified-site-<account-id>` afterwards if you want the files gone. Delete `codified-enquiries` only when the saved briefs are no longer needed. Leave the hosted zone and the domain registration. The artefact bucket `codified-artifacts-<account-id>` is outside the stack; empty and delete it if you want the packages gone.

## If the first deploy fails

- Certificate validation stays in progress when the hosted zone's nameservers are not the ones on the domain registration. Check Route 53 domain registration and the hosted zone NS records. Do not create a second hosted zone.
- A missing hosted zone stops the script before CloudFormation starts.
- CloudFront takes several minutes on the first create. Leave the script running. `aws cloudformation deploy` waits.
- Creating the enquiry function needs permission to create the IAM role `codified-enquiry`. Without that, CloudFormation rolls the site stack back and does not upload the new page. The enquiries table is retained if it was created. Delete the empty table `codified-enquiries` before the next attempt so the name is free.
