"""promptfoo provider: send one email through the project's extractor."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from claim_extractor.__main__ import load_env, process  # noqa: E402
from claim_extractor.complete import read_policies  # noqa: E402
from claim_extractor.extractor import Extractor  # noqa: E402
from evals.scoring import FIELDS  # noqa: E402


def call_api(prompt, options, context):
    load_env(ROOT / ".env")
    email = {k: context["vars"][k] for k in ("email_id", "received_at", "from_name", "subject", "body")}
    policy_list = os.environ.get("EVAL_POLICY_LIST")
    row = process(email, Extractor(), read_policies(policy_list) if policy_list else None,
                  os.environ.get("EVAL_STORM_DATE") or None)
    if "extraction failed" in row["reasons"]:
        return {"error": row["reasons"]}
    return {"output": json.dumps({f: row[f] for f in FIELDS})}
