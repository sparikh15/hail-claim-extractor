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

## Rules

- `hp 123456` and `HP123456` are rewritten as `HP-123456`. A number without `HP` is flagged.
- "Saturday" or "yesterday" is resolved from the received date. "This weekend" alone is flagged.
- The policy number, street, city and ZIP must appear in the email, so invented values are flagged.
- If the model fails on an email, that email is flagged, not dropped.

## Test

    python3 -m unittest

Claim data is personal information. `data/`, `output/` and all CSV files are ignored by git.
