"""Checks and the owner's approval that a real filing run needs. Dry runs only report them."""
import hashlib
import json
import re
from datetime import datetime

from .complete import ADDRESS_NOTE
from .route_claim import find_policy_row, on_policy

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY_WORDS = r"\b(?:" + "|".join(WEEKDAYS) + r"|yesterday|today|this (?:morning|afternoon|evening)|\d{1,2}/\d{1,2}" \
            r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2})\b"
MIN_SENDERS_ON_POLICY = 0.5  # below this, suspect the policy list itself, not the customers


class NotApproved(Exception):
    """A real run must not start."""


def _squash(text):
    return " ".join(text.lower().split())


def extraction_problems(claim, email, policy_row=None):
    """Compare one extracted claim with its email, without using the model.

    Returns (wrong, missing). A wrong detail could be filed, so it blocks a real run. A missing one is only a
    warning, because route_claim already sends claims with missing details to review. Address parts noted as completed
    from the policy list are compared with policy_row instead.
    """
    text = email["subject"] + "\n" + email["body"].split("-----Original message-----")[0]
    wrong, missing = [], []

    written = set(re.findall(r"(?:HP[\s-]*|#\s*)([0-9]{6})\b", text, re.IGNORECASE))
    extracted = {re.sub(r"\D", "", claim["policy_number"])} - {""}
    if written != extracted:
        (wrong if extracted else missing).append(f"policy number: email has {sorted(written) or 'none'}, extracted {sorted(extracted) or 'none'}")

    on_list = []
    if ADDRESS_NOTE in claim.get("notes", "") and isinstance(policy_row, dict):
        on_list = [_squash(policy_row[c]) for c in ("property_address", "city", "state", "zip_code")]
    address = re.sub(r",? ?\b[A-Z]{2}\b(?= [0-9]{5}|$)", ",", claim["address"])  # split the state from the ZIP
    for part in filter(None, (p.strip() for p in address.split(","))):
        if _squash(part) not in _squash(text) and _squash(part) not in on_list:
            wrong.append(f"address: '{part}' is not in the email")
    if re.search(r"\bTX\s+[0-9]{5}\b", text) and not re.search(r"[0-9]{5}$", claim["address"]):
        missing.append("address: email has a ZIP code that was not extracted")

    day_words = [w.lower() for w in re.findall(DAY_WORDS, text, re.IGNORECASE)]
    if claim["incident_date"]:
        day = datetime.strptime(claim["incident_date"], "%d-%m-%Y").date()
        named = [d for d in WEEKDAYS if d in day_words]
        if day > datetime.fromisoformat(email["received_at"]).date():
            wrong.append("date: after the email was received")
        elif named and WEEKDAYS[day.weekday()] not in named:
            wrong.append(f"date: {claim['incident_date']} is not a {' or '.join(named)}")
    elif day_words:
        missing.append(f"date: none extracted, but the email says '{day_words[0]}'")
    return wrong, missing


def policy_list_problems(joined, policies):
    """Look for signs that the policy list is the wrong one or has been altered."""
    problems, senders, matching = [], 0, 0
    for claim, match, _ in joined:
        if not claim["policy_number"]:
            continue
        row = find_policy_row(claim, policies)
        if not isinstance(row, dict):
            continue
        senders += 1
        matching += on_policy(claim["from_name"], row)
        for name in filter(None, match["portal_insured_name"].split("; ")):
            if not on_policy(name, row):
                problems.append(f"{claim['email_id']}: the portal and the policy list name different people "
                                f"on {row['policy_number']}")
    if not senders:
        problems.append("no claim's policy number is on the policy list")
    elif matching < MIN_SENDERS_ON_POLICY * senders:
        problems.append(f"only {matching} of {senders} senders are named on the policy they quote")
    return problems


def check_inputs(joined, policies):
    """Print both checks and any warnings. Returns the problems that block a real run."""
    extraction, warnings = [], []
    for claim, _, email in joined:
        wrong, missing = extraction_problems(claim, email, find_policy_row(claim, policies))
        extraction += [f"{claim['email_id']}: {p}" for p in wrong]
        warnings += [f"{claim['email_id']}: {p}" for p in missing]
    policy_list = policy_list_problems(joined, policies)
    for title, problems in (("Extraction matches the emails", extraction), ("Policy list looks right", policy_list)):
        print(f"{'PASS' if not problems else 'FAIL'}  {title}")
        for problem in problems:
            print(f"      {problem}")
    if warnings:
        print("WARN  Details that may have been missed (these claims go to review)")
        for warning in warnings:
            print(f"      {warning}")
    return extraction + policy_list


def _fingerprints(files):
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}


def approve(name, files, run_folder, problems):
    """Record the owner's approval of exactly these input files."""
    if problems:
        raise NotApproved("cannot approve while a check fails")
    if not name.strip():
        raise NotApproved("give the name of the person approving")
    logs = sorted(run_folder.glob("filing_run_log_*_dry_run.csv"))
    if not logs or logs[-1].stat().st_mtime < max(p.stat().st_mtime for p in files.values()):
        raise NotApproved("do a dry run on these exact files first")
    record = {"approved_by": name.strip(), "approved_at": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
              "dry_run_log": logs[-1].name, "files": _fingerprints(files)}
    path = run_folder / "approval.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def require_approval(files, run_folder, problems):
    """Stop a real run unless the checks pass and these exact files were approved."""
    if problems:
        raise NotApproved("a check failed, so nothing was filed")
    path = run_folder / "approval.json"
    if not path.exists():
        raise NotApproved('not approved yet. Do a dry run, check its log, then run with --approve "Your Name"')
    changed = [n for n, h in _fingerprints(files).items() if json.loads(path.read_text())["files"].get(n) != h]
    if changed:
        raise NotApproved(f"changed since approval: {', '.join(changed)}. Do a dry run and approve again")
