"""Score the extractor against the Clerk Answer Key.

    .venv/bin/python -m evals.run --emails emails.csv

Sends every email to the model, then saves a report in evals/reports/. Exits with 1 if accuracy is under the target.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from claim_extractor.__main__ import day_month_year

from .dataset import generate_tests
from .scoring import FIELDS, compare

HERE = Path(__file__).resolve().parent
ANSWER_KEY = HERE / "data" / "Clerk Answer Key for the 30 Sample Claim Emails.csv"
TARGET = 0.95


def run_promptfoo(folder):
    """Run the eval and return promptfoo's result for each email."""
    bin_folder = HERE / "node_modules" / ".bin"
    if not (bin_folder / "promptfoo").exists():
        raise ValueError("promptfoo is not installed, run: npm install --prefix evals")
    env = {**os.environ, "PATH": f"{bin_folder}{os.pathsep}{os.environ['PATH']}", "PROMPTFOO_PYTHON": sys.executable,
           "PROMPTFOO_CONFIG_DIR": str(HERE / ".promptfoo"), "PROMPTFOO_DISABLE_TELEMETRY": "1",
           "PROMPTFOO_DISABLE_UPDATE": "1"}
    results = folder / "results.json"
    done = subprocess.run(["promptfoo", "eval", "-c", str(HERE / "promptfooconfig.yaml"), "--no-cache", "--no-table",
                           "--no-progress-bar", "-j", "4", "-o", str(results), "-o", str(folder / "report.html")],
                          cwd=HERE, env=env, capture_output=True, text=True)
    if not results.exists():
        raise ValueError(f"promptfoo did not finish:\n{done.stdout[-1500:]}\n{done.stderr[-1500:]}")
    return json.loads(results.read_text())["results"]["results"]


def tally(tests, results):
    """Score every email in the dataset. One with no usable answer counts as wrong on every field."""
    answers = {}
    for result in results:
        output = (result.get("response") or {}).get("output")
        answers[result["vars"]["email_id"]] = json.loads(output) if isinstance(output, str) else output
    rows = []
    for test in tests:
        v = test["vars"]
        got, expected = answers.get(v["email_id"]), {f: v[f"expected_{f}"] for f in FIELDS}
        rows.append((v["email_id"], got, expected, compare(got, expected) if got else dict.fromkeys(FIELDS, False)))
    return rows


def summary(rows, emails, key, helpers):
    right = {f: sum(r[3][f] for r in rows) for f in FIELDS}
    total, possible = sum(right.values()), len(rows) * len(FIELDS)
    passed = total / possible >= TARGET
    lines = [f"# Extraction accuracy: {'PASS' if passed else 'FAIL'}", "",
             f"{total} of {possible} fields right ({total / possible:.1%}). The target is {TARGET:.0%}.", "",
             "| Field | Right | Out of | Accuracy |", "| --- | --- | --- | --- |"]
    lines += [f"| {f} | {right[f]} | {len(rows)} | {right[f] / len(rows):.1%} |" for f in FIELDS]
    lines += [f"| **Overall** | **{total}** | **{possible}** | **{total / possible:.1%}** |", "",
              f"{sum(all(r[3].values()) for r in rows)} of {len(rows)} emails are right on every field.", "", "## Wrong fields", ""]
    wrong = [(i, f, got, exp) for i, got, exp, ok in rows for f in FIELDS if not ok[f]]
    if wrong:
        lines += ["| Email | Field | Extracted | Answer key |", "| --- | --- | --- | --- |"]
        lines += [f"| {i} | {f} | {got[f] or '(blank)' if got else '(no answer from the model)'} | {exp[f] or '(blank)'} |"
                  for i, f, got, exp in wrong]
    else:
        lines.append("None.")
    lines += ["", f"Run {datetime.now():%Y-%m-%d %H:%M} on `{Path(emails).name}` with the answer key `{Path(key).name}`. {helpers}"]
    return "\n".join(lines) + "\n", passed


def main():
    parser = argparse.ArgumentParser(prog="evals.run", description="Score the extractor against the Clerk Answer Key.")
    parser.add_argument("--emails", type=Path, required=True)
    parser.add_argument("--answer-key", type=Path, default=ANSWER_KEY)
    parser.add_argument("--policy-list", type=Path, help="as in claim_extractor")
    parser.add_argument("--storm-date", type=day_month_year, metavar="DD-MM-YYYY", help="as in claim_extractor")
    args = parser.parse_args()
    os.environ["EVAL_POLICY_LIST"] = str(args.policy_list.resolve()) if args.policy_list else ""
    os.environ["EVAL_STORM_DATE"] = args.storm_date or ""
    used = [t for t in (args.policy_list and f"the policy list `{args.policy_list.name}`",
                        args.storm_date and f"the storm date {args.storm_date}") if t]
    helpers = f"Gaps were filled from {' and '.join(used)}." if used else "Read from the emails alone."
    os.environ["EVAL_EMAILS"], os.environ["EVAL_ANSWER_KEY"] = str(args.emails.resolve()), str(args.answer_key.resolve())
    try:
        tests = generate_tests()  # also checks the files before any email is sent
        folder = HERE / "reports" / f"{datetime.now():%Y-%m-%d_%H%M%S}"
        folder.mkdir(parents=True)
        text, passed = summary(tally(tests, run_promptfoo(folder)), args.emails, args.answer_key, helpers)
    except (OSError, ValueError) as error:
        sys.exit(f"Error: {error}")
    (folder / "summary.md").write_text(text)
    print(text + f"\nSaved to {folder}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
