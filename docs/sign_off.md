# Sign-off note

For Marcus, 30 December 2026

**Decision: go for a supervised dry run on real customer emails, once the conditions below are met. No-go for automatic
filing.**

| Check | Measured | Bar | |
| --- | --- | --- | --- |
| Field accuracy | 90 of 90 (100%) | 95% | Clears |
| Duplicates filed | 0 among the 12 filed | 0 | Clears |
| Doubtful emails sent to a clerk | 8 of 8 (100%) | 100% | Clears |

## Warnings

- **Small sample:** the agent was built and tested on the same 30 made-up emails, so expect a lower score on new ones.
- **The 100% had help:** 5 of the 90 values were filled in, 3 addresses from the policy list and 2 dates from the known
  storm date. From the emails alone it is 85 of 90 (94.4%), which does not clear 95%.
- **Scores move slightly between runs.** A rerun on 30 December got 89 of 90, because the model gave no storm date for
  HCE-015. That claim still goes to a clerk, but for a missing date instead of as already filed.
- **Three of the filled-in values cannot be proved right:** the answer key also took those address details from the policy list, so a
  mistake in the list would not show.
- **The 0 duplicates covers only the 12 filed.** Another 10 claims that should be filed are still with the clerk, so count
  again once they are. Three emails with no policy number could not be checked, and were not filed.
- **Not tested:** the portal login, and the insurer's own portal.

## First step: supervised dry run

Before it starts:

1. The real emails and a current policy list are in place, in a private copy of this repo. This one is public.
2. Someone has confirmed that customer emails may be sent to OpenRouter, which runs the model.

During it:

1. The agent runs with `--dry-run` only, so it submits nothing.
2. A clerk checks every result against its email, starting with any that have something in the `notes` column.
3. The clerk **searches the insurer's portal by hand** for each policy number and loss date before filing anything. The
   agent has only ever searched the local copy.
4. The clerk files the claims.

Stop and report back if the agent would have filed a claim that is wrong or already exists.

## Before automatic filing

- At least 95% on emails the agent has not seen
- The login and one supervised claim working on the insurer's own portal
- The after-filing duplicate check built into every run
- A new sign-off

## What has been approved so far

Sanket Parikh approved the final filing run on the sample data on 29 December 2026, after its dry run. It filed 12 claims
in the local portal. The record is in
[approval.json](../results/filing_run_2026-12-29/approval.json). Nothing has been approved for real customer claims.
