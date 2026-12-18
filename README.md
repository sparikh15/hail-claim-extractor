# Hail claim extractor

Reads hail damage emails from a CSV, extracts claim fields with `meta/muse-ember-1.1`, and checks them in Python.
Claims with a missing or badly formatted field go to a clerk.

| Field | Format |
| --- | --- |
| Address | `Street, City, ST ZIP` |
| Policy number | `HP-XXXXXX` |
| Date of incident | `DD-MM-YYYY` |

## Run

Needs Python 3.9+ and no packages. Copy `.env.example` to `.env`, add your OpenRouter API key, then:

    python3 -m claim_extractor path/to/emails.csv

To try one email and print the result without writing files, add `--only HCE-005`.

Each run saves to its own dated folder, such as `output/2026-12-18_164500/`:

- `all_claims.csv`: every claim, with `needs_review` (yes/no) and the reasons
- `claims.csv`: claims that passed every check
- `flagged_for_clerk.csv`: the rest, with reasons and the original email

The model is called through OpenRouter. To use another provider with OpenAI-style
`/chat/completions` requests, change `LLM_BASE_URL`.

The model's instructions are in `claim_extractor/prompt.md`.

## Results

Run on 18 December 2026 with `meta/muse-ember-1.1`, on a sample of 30 emails about one storm:

| Outcome | Emails |
| --- | --- |
| Clean | 21 (70%) |
| Flagged for the clerk | 9 (30%) |
| Total | 30 |

Why claims were flagged:

| Reason | Claims |
| --- | --- |
| Policy number missing (3) or written without `HP` (2) | 5 |
| Address missing (1) or without state and ZIP (2) | 3 |
| No specific incident date, only "this weekend" | 2 |

The reasons add up to 10 because one claim had both a policy number and an address problem.

Clean means the fields are present and correctly formatted. It does not confirm that the policy exists
or that the claim is not a duplicate. Clerk time was not measured.

## Rules

- `hp 123456` and `HP123456` are rewritten as `HP-123456`. A number without `HP` is flagged.
- "Saturday" or "yesterday" is resolved from the received date. "This weekend" alone is flagged.
- The policy number, street, city and ZIP must appear in the email, so invented values are flagged.
- If the model fails on an email, that email is flagged, not dropped.

## Test

    python3 -m unittest

Claim data is personal information. `data/`, `output/` and all CSV files are ignored by git.
