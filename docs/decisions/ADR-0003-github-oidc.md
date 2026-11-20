# ADR-0003: GitHub OIDC deploy

- Status: Accepted
- Date: 2026-11-20

## Context

Publishing should be one action from GitHub, without a long-lived access key in the repository. The same publish has to be possible from the Windows laptop. Mitigate and Atlantis Filtration already use a deploy role that GitHub assumes with OIDC.

## Decision

- `scripts/deploy-site.sh` is the publish implementation. `scripts/deploy-aws.ps1` calls it through Git Bash.
- GitHub Actions assumes `codified-github-deploy` with `id-token: write`. The workflow refuses any other role name. The trust policy allows only `refs/heads/main` on this repository.
- `scripts/bootstrap-github-oidc.ps1` creates or updates that role from `infrastructure/github-deploy-policy.json`. The policy is filled with the account id and the existing hosted zone id at bootstrap time. Placeholders are not committed as real values.
- The deploy role can change the `codified-site` and `codified-certificate` stacks, the two named buckets, the enquiry function, its role, its log group, its table, and the HTTP API. It cannot send email, and it cannot read or write enquiry items.
- CloudFront create and update permissions are on `*`. CloudFront does not scope those actions to a distribution that does not exist yet.
- Lambda packages go to `codified-artifacts-<account-id>`, created by the script if it is missing. The site bucket is created by the stack. That split lets the first deploy package the function before the site bucket exists.

## Consequences

- A push to `main` that changes the site, the function, or the templates publishes after the role variable is set. A manual run from the Actions tab does the same.
- The bootstrap script needs an identity that can create IAM roles. Day-to-day deploys use the tighter role.
- The artefact bucket is outside the stack. Deleting the stack does not delete old packages. The lifecycle rule expires them after 30 days.
