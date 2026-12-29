"""One promptfoo test per email, paired with its answer key row by email id."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from claim_extractor.__main__ import read_emails  # noqa: E402
from evals.scoring import FIELDS, read_key  # noqa: E402

EMAIL_FIELDS = ("email_id", "received_at", "from_name", "subject", "body")


def generate_tests(config=None):
    emails, key = read_emails(os.environ["EVAL_EMAILS"]), read_key(os.environ["EVAL_ANSWER_KEY"])
    ids = [e["email_id"] for e in emails]
    if len(set(ids)) != len(ids) or set(ids) != set(key):
        raise ValueError(f"emails and answer key do not cover the same ids: {sorted(set(ids) ^ set(key))}")
    return [{"description": e["email_id"],
             "vars": {**{f: e[f] for f in EMAIL_FIELDS}, **{f"expected_{f}": key[e["email_id"]][f] for f in FIELDS}}}
            for e in emails]
