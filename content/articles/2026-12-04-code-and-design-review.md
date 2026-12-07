# A review, then a decision

Codified checks its own changes in two ways. One reads the change. One reads the whole site. A person decides what to do with the findings.

I build this site with an agent in Cursor. That is fast, and speed needs a second look that is not the same agent that wrote the code. The second look is a GitHub Actions workflow. It runs when a pull request is opened or updated, and I can also start it by hand.

## Two reviews

A pull request uses a diff review. The workflow reads the latest change and comments on that change. It does not wander off into the rest of the repository.

A design review is the manual run. I choose that scope when I want the whole repository read as a system: the pages, the enquiry API, the admin page, the CloudFormation template, and the way a deploy reaches AWS. A design review is where scale, permissions, recovery, and abuse show up. A diff review will not see those if the lines that cause them were not in the latest commit.

Both runs use the same pinned workflow. The steps are taken from one commit of a shared repository, not from a tag that someone else can move. The review process cannot be quietly rewritten between one week and the next.

## What the check writes down

Two tools write the report.

Semgrep looks for known security mistakes in the workflows and the code. A mutable GitHub Action tag is the sort of thing it is there to catch.

A model then reads the scope I asked for and writes findings in plain groups: what must be fixed, what should change in the design, and smaller notes. The report stays on the workflow run. I can download it and work through it.

The model is not the publisher. It does not merge the pull request, and it does not change the live site.

## A finding is not a verdict

The check records the findings and leaves the judgement to the reviewer. A critical note does not by itself fail the workflow. That is deliberate.

A scanner and a model are good at raising risks. They are also happy to raise something that is already handled, or to rank a cost trade-off as if it were a defect. If every critical line failed the check, I would be pushed to "fix" the report instead of reading it. The useful habit is to take each finding, confirm it against the code, and then change the system or write down why it stays.

An example from the first design review of this site: the report said there was no rollback page. The deploy notes already described how to publish an earlier copy. The missing piece was recovery of a picture, a table item, and an admin authenticator. The finding was half right. A failed check would have hidden that distinction.

When the review tool itself cannot run, that is a different matter. A missing report is not a clean bill of health.

## Why this is a good fit

The tests and the review do different jobs.

The test suite runs on every push and pull request. Publishing to AWS runs those tests first and only then assumes the deploy role. A broken enquiry check or a broken template does not go out because a review sounded confident.

The review looks for risks the tests were not written to name. Caching of public reads, a list that stops at a fixed page, a deploy role that can delete the database, a form that could be used to send mail: those are design questions. They belong in a written report that a person can accept, reject, or schedule.

Keeping the review advisory, and the tests mandatory, matches how this practice actually ships. One person can move quickly with an agent. The agent does not get the last word. The report is the record of the second look, and the decision stays with the person who will have to operate the site afterwards.
