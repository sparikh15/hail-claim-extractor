"""Route every claim, file the certain ones, and queue the rest for a clerk.

    .venv/bin/python -m claim_extractor.filing_run --emails emails.csv --policy-list policy_list_export.csv --dry-run

Do a dry run first, check its log, then approve with --approve "Your Name". Without either option, claims are
really submitted to the portal, which is refused unless the checks pass and these exact files were approved.
"""
import argparse
import csv
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

from .__main__ import load_env, read_emails, safe_cell
from .approval import NotApproved, approve, check_inputs, require_approval
from .file_claim import StopFiling, file_claim, log_in
from .portal_match import add_missing_prefix, find_claims_file, is_already_filed, search_portal
from .route_claim import ALREADY_FILED, FILE, REVIEW, find_policy_row, route_claim

FAILED = "failed"  # filing was tried or due but did not finish; the claim still goes to the clerk

LOG_COLUMNS = ("claim_id", "policy_number", "outcome", "claim_number_or_reason", "time")
QUEUE_COLUMNS = ("claim_id", "reason", "policy_number", "from_name", "from_email", "received_at", "subject", "body")
POLICY_COLUMNS = ("policy_number", "policyholder_name", "co_insured_name", "property_address", "city", "state",
                  "zip_code", "policy_status", "coverage_start_date")

# The form needs one peril, which the extractor does not save.
DAMAGE_WORDS = {
    "ROOF": r"\broofs?\b|shingle|ridge cap",
    "SIDING": r"\bsiding\b|\bvinyl\b",
    "WINDOWS": r"window|\bglass\b|french door|patio door",
    "GUTTERS": r"gutter|downspout",
    "OTHER": r"carport|fence|skylight|garage door|\bshed\b|\bAC unit\b|\btrim\b",
}


def damage_types(email):
    """Every damage type the email mentions, ignoring any quoted earlier message."""
    text = email["subject"] + "\n" + email["body"].split("-----Original message-----")[0]
    return [peril for peril, words in DAMAGE_WORDS.items() if re.search(words, text, re.IGNORECASE)]


def read_csv(path, required=()):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    missing = [c for c in required if not rows or c not in rows[0]]
    if missing:
        raise ValueError(f"{path} is empty or missing columns: {', '.join(missing)}")
    return rows


def join_inputs(claims, matches, emails):
    """Pair each claim with its email and phone match, refusing to guess if the files do not line up."""
    by_id = {e["email_id"]: e for e in emails}
    ids = [c["email_id"] for c in claims]
    if len(set(ids)) != len(ids) or len(by_id) != len(emails) or set(ids) != set(by_id):
        raise ValueError("claims and emails do not have the same unique email ids")
    if len(matches) != len(claims):
        raise ValueError("claims and phone matches have different row counts")
    joined = []
    for claim, match in zip(claims, matches):  # the match file has no email id, only the same row order
        expected = (add_missing_prefix(claim["policy_number"])[0], claim["incident_date"])
        if (match["extracted_policy"], match["extracted_loss_date"]) != expected:
            raise ValueError(f"phone match row for {claim['email_id']} does not line up, rerun portal_match")
        email = by_id[claim["email_id"]]
        joined.append(({**claim, "from_name": email["from_name"]}, match, email))
    return joined


def handle_claim(claim, match, email, policies, get_page, dry_run):
    """Return (outcome, claim number or reason) for one claim."""
    policy_row = find_policy_row(claim, policies)
    route, reason = route_claim(claim, policy_row, match)
    if route != FILE:
        return REVIEW, reason
    perils = damage_types(email)
    if len(perils) != 1:
        return REVIEW, "damage type is unclear: " + (", ".join(perils) or "none mentioned")
    page = get_page()
    # Look again now: the phone match file may be older than the last filing run.
    for row in search_portal(page, policy_row["policy_number"]):
        if is_already_filed(policy_row["policy_number"], claim["incident_date"], row):
            return REVIEW, ALREADY_FILED
    number = file_claim(page, route, claim, policy_row, perils[0], dry_run)
    return ("dry run", "form filled, not submitted") if dry_run else ("filed", number)


def run(joined, policies, out_dir, dry_run):
    """Write one log line per claim as it is decided. Returns the log path, queue path and outcome counts."""
    stamp = f"{datetime.now():%Y-%m-%d_%H%M%S}" + ("_dry_run" if dry_run else "")
    log_path = out_dir / f"filing_run_log_{stamp}.csv"
    queue_path = out_dir / f"clerk_review_queue_{stamp}.csv"
    counts, stopped = Counter(), None

    # Mode "x" refuses to overwrite an earlier log.
    with open(log_path, "x", newline="", encoding="utf-8") as log_file, \
            open(queue_path, "x", newline="", encoding="utf-8") as queue_file, \
            sync_playwright() as playwright:
        log, queue = csv.writer(log_file), csv.writer(queue_file)
        log.writerow(LOG_COLUMNS)
        queue.writerow(QUEUE_COLUMNS)
        pages = []

        def get_page():
            """Open the browser and log in the first time a claim needs the portal."""
            if not pages:
                page = playwright.chromium.launch().new_page()
                page.set_default_timeout(10_000)
                if dry_run:  # a second safeguard: block form submissions altogether
                    page.route("**/claim/new", lambda route: route.abort()
                               if route.request.method == "POST" else route.continue_())
                log_in(page)
                pages.append(page)
            return pages[0]

        def portal_page():
            if stopped:
                raise StopFiling(f"not attempted, filing had stopped: {stopped}")
            return get_page()

        for claim, match, email in joined:
            try:
                outcome, detail = handle_claim(claim, match, email, policies, portal_page, dry_run)
            except StopFiling as error:
                outcome, detail = FAILED, str(error)
                stopped = stopped or detail
            except Exception as error:  # one bad claim must not cost the others their log line
                outcome, detail = FAILED, f"not filed: {str(error).splitlines()[0] if str(error) else repr(error)}"
            policy = add_missing_prefix(claim["policy_number"])[0]
            log.writerow([safe_cell(v) for v in (claim["email_id"], policy, outcome, detail,
                                                 f"{datetime.now():%Y-%m-%d %H:%M:%S}")])
            log_file.flush()  # keep what has been filed on record even if the run is cut short
            if outcome in (REVIEW, FAILED):
                queue.writerow([safe_cell(v) for v in (claim["email_id"], detail, policy, email["from_name"],
                                                       email["from_email"], email["received_at"],
                                                       email["subject"], email["body"])])
                queue_file.flush()
            counts[outcome] += 1
            print(f"{claim['email_id']}  {outcome}: {detail}")
    return log_path, queue_path, counts


def main():
    parser = argparse.ArgumentParser(prog="claim_extractor.filing_run", description="File claims or queue them for review.")
    parser.add_argument("--emails", type=Path, required=True)
    parser.add_argument("--policy-list", type=Path, required=True)
    parser.add_argument("--run", type=Path, help="extractor run folder (default: the newest)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="fill forms but never submit them")
    mode.add_argument("--approve", metavar="NAME", help="record your approval of a real run, filing nothing now")
    args = parser.parse_args()
    load_env()
    claims_file = find_claims_file(args.run)
    try:
        files = {"claims": claims_file, "phone matches": claims_file.parent / "existing_claim_matches.csv",
                 "emails": args.emails, "policy list": args.policy_list}
        joined = join_inputs(read_csv(claims_file), read_csv(files["phone matches"], ("portal_insured_name",)),
                             read_emails(args.emails))
        policies = read_csv(args.policy_list, POLICY_COLUMNS)
        problems = check_inputs(joined, policies)
        if args.approve is not None:
            print(f"Approval saved to {approve(args.approve, files, claims_file.parent, problems)}")
            return
        if not args.dry_run:
            require_approval(files, claims_file.parent, problems)
        log_path, queue_path, counts = run(joined, policies, claims_file.parent, args.dry_run)
    except (OSError, ValueError, NotApproved) as error:
        sys.exit(f"Error: {error}")
    print(f"\n{sum(counts.values())} of {len(joined)} claims logged: "
          + ", ".join(f"{count} {outcome}" for outcome, count in counts.items()))
    print(f"Log: {log_path}\nClerk queue: {queue_path}")


if __name__ == "__main__":
    main()
