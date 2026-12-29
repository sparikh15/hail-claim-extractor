"""Usage: python3 -m claim_extractor emails.csv [--policy-list list.csv] [--storm-date DD-MM-YYYY] [--only HCE-005]"""
import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .complete import complete, read_policies
from .extractor import ConfigError, ExtractionError, Extractor, email_text
from .validator import validate

EMAIL_COLUMNS = ("email_id", "received_at", "from_name", "from_email", "subject", "body")
CLAIM_COLUMNS = ("email_id", "policy_number", "address", "incident_date")
ALL_COLUMNS = CLAIM_COLUMNS + ("needs_review", "reasons", "notes")
FLAG_COLUMNS = CLAIM_COLUMNS + ("reasons", "from_name", "from_email", "received_at", "subject", "body")


def load_env(path=Path(".env")):
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def read_emails(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in EMAIL_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ConfigError(f"{path} is missing columns: {', '.join(missing)}")
        return list(reader)


def process(email, extractor, policies=None, storm_date=None):
    """Always returns a row, so no email is silently dropped."""
    try:
        fields = extractor.extract(email)
        claim, reasons = validate(fields, email_text(email), email["received_at"])
        claim, reasons, notes = complete(claim, reasons, fields, email, policies, storm_date)
    except ExtractionError as error:
        claim = {"policy_number": "", "address": "", "incident_date": ""}
        reasons, notes = [f"extraction failed: {error}"], []
    return {**email, **claim, "needs_review": "yes" if reasons else "no", "reasons": "; ".join(reasons),
            "notes": "; ".join(notes)}


def safe_cell(value):
    """Stop spreadsheets running email text as a formula."""
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows([safe_cell(row[c]) for c in columns] for row in rows)


def new_run_folder(out_dir):
    """Make a new dated folder, so a run never overwrites an earlier one."""
    stamp = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    folder, count = out_dir / stamp, 1
    while True:
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            count += 1
            folder = out_dir / f"{stamp}_{count}"


def run(emails, extractor, out_dir, policies=None, storm_date=None):
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda email: process(email, extractor, policies, storm_date), emails))
    clean = [r for r in rows if not r["reasons"]]
    flagged = [r for r in rows if r["reasons"]]
    folder = new_run_folder(out_dir)
    write_csv(folder / "all_claims.csv", ALL_COLUMNS, rows)
    write_csv(folder / "claims.csv", CLAIM_COLUMNS, clean)
    write_csv(folder / "flagged_for_clerk.csv", FLAG_COLUMNS, flagged)
    return clean, flagged, folder


def day_month_year(text):
    datetime.strptime(text, "%d-%m-%Y")  # argparse reports the ValueError
    return text


def main():
    parser = argparse.ArgumentParser(prog="claim_extractor", description="Extract hail claims from emails.")
    parser.add_argument("emails", type=Path)
    parser.add_argument("--out", type=Path, default=Path("output"))
    parser.add_argument("--policy-list", type=Path, help="complete addresses the email only gives in part")
    parser.add_argument("--storm-date", type=day_month_year, metavar="DD-MM-YYYY",
                        help='the known storm date, for emails that only say "this weekend"')
    parser.add_argument("--only", metavar="EMAIL_ID", help="run one email and print the result, writing no files")
    args = parser.parse_args()
    load_env()
    try:
        emails = read_emails(args.emails)
        policies = read_policies(args.policy_list) if args.policy_list else None
        if args.only:
            emails = [e for e in emails if e["email_id"] == args.only]
            if not emails:
                raise ConfigError(f"no email with id {args.only}")
            row = process(emails[0], Extractor(), policies, args.storm_date)
            for column in CLAIM_COLUMNS:
                print(f"{column}: {row[column]}")
            print(f"status: {'FLAGGED: ' + row['reasons'] if row['reasons'] else 'clean'}")
            print(f"notes: {row['notes'] or 'none'}")
            return
        clean, flagged, folder = run(emails, Extractor(), args.out, policies, args.storm_date)
    except (ConfigError, OSError, ValueError) as error:
        sys.exit(f"Error: {error}")
    print(f"Saved to {folder}")
    print(f"{len(clean)} clean claims, {len(flagged)} flagged for the clerk")
    for row in flagged:
        print(f"  {row['email_id']}: {row['reasons']}")


if __name__ == "__main__":
    main()
