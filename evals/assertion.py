"""promptfoo assertion: which fields agree with the answer key."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from evals.scoring import FIELDS, compare  # noqa: E402


def get_assert(output, context):
    extracted = json.loads(output) if isinstance(output, str) else output
    expected = {f: context["vars"][f"expected_{f}"] for f in FIELDS}
    right = compare(extracted, expected)
    wrong = [f"{f}: got '{extracted[f]}', key says '{expected[f]}'" for f in FIELDS if not right[f]]
    return {"pass": not wrong, "score": sum(right.values()) / len(FIELDS), "reason": "; ".join(wrong) or "all fields right",
            "namedScores": {f: float(right[f]) for f in FIELDS}}
