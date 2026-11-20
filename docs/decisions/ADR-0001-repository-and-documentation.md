# ADR-0001: Repository and documentation structure

- Status: Accepted
- Date: 2026-11-20

## Context

Codified will be developed incrementally in Cursor, in the same way as Mitigate and Atlantis Filtration. The GitHub repository is private. The working machine is Windows. Python is the preferred backend language.

## Decision

Use the Mitigate layout: `frontend/`, `backend/`, `infrastructure/`, `docs/`, `scripts/`, and `.cursor/rules/`.

Product facts, architecture, delivery notes, operations, and decisions are Markdown in the repository. Cursor rules are `.mdc` files. Secrets and saved enquiries stay out of git.

Python is the language for the local server, the enquiry function, and the tests. The public pages are HTML, CSS, and a small script.

## Consequences

- The repository can be reviewed and deployed without a second source of truth.
- Sensitive information can still be committed by mistake. `.gitignore` excludes `.env`, keys, and `.local/`. Review every commit.
- The layout has a backend before most of the practice's future pages exist, so a later article or example page has an obvious home in `frontend/src/`.
