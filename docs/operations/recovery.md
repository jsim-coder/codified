# Recovery

Publishing an earlier copy of the site is in [deploy.md](deploy.md). This page covers a deleted picture, a deleted table item, and an admin who has lost the authenticator.

The live names below are the `codified` prefix. A stack deployed with another `CODIFIED_NAME_PREFIX` uses that prefix instead.

## A picture was deleted or overwritten

The site bucket keeps old versions for 30 days. After that, a noncurrent version expires.

1. List versions for the key, for example `media/posts/light-bulb.webp` or `media/projects/mitigate/01.jpg`.

```powershell
aws s3api list-object-versions --bucket codified-site-ACCOUNT --prefix media/posts/light-bulb.webp --region ap-southeast-2
```

2. Copy the version you want back over the current key. Replace `VERSION` with the version id from the list.

```powershell
aws s3api copy-object --bucket codified-site-ACCOUNT --key media/posts/light-bulb.webp --copy-source "codified-site-ACCOUNT/media/posts/light-bulb.webp?versionId=VERSION" --region ap-southeast-2
```

A picture uploaded for an article or project that was never saved sits under `media/incoming/`. CloudFront cannot read that prefix. Delete a leftover incoming object from the S3 console if you do not need it.

## A brief or an article was deleted

`codified-enquiries` and `codified-articles` have point-in-time recovery. A restore is available for 35 days.

1. In DynamoDB in ap-southeast-2, open the table, then Backups, then Restore to point in time.
2. Restore to a new table name, such as `codified-enquiries-restore`. Do not restore onto the live table name.
3. Copy the missing items from the restored table into `codified-enquiries` or `codified-articles`. The function keeps reading the live table names.
4. Delete the restored table when the copy is done.

The enquiry list shows 100 briefs at a time. **Older briefs** on `/admin.html` loads the next page. The partition key stays `ENQUIRY`.

## The admin authenticator is gone

The user pool is `codified-admin`. The user is `james.renouf@gmail.com`. The pool requires an authenticator app. A forgotten password uses the verified email. A lost authenticator does not.

1. In the Cognito console in ap-southeast-2, open the user pool and the user.
2. Reset the software token for that user.
3. Sign in at `/admin.html` and register a new authenticator.

Leave MFA required. Do not create a second user pool.

## The stack is deleted

`codified-site` retains the bucket. `codified-enquiries` and `codified-articles` are retained. The steps for deleting the stacks, and what to empty afterwards, are in [deploy.md](deploy.md).
