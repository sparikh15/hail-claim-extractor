"""Fill gaps the email leaves open, from the policy list and the known storm date. Every fill gets a note.

Only blanks are filled. Anything the email does say is never changed, and any disagreement leaves the claim flagged.
"""
import csv
import re
from datetime import datetime

from .route_claim import find_policy_row, on_policy, same_street

POLICY_COLUMNS = ("policy_number", "policyholder_name", "co_insured_name", "property_address", "city", "state", "zip_code")
ADDRESS_NOTE = "address completed from the policy list"
DATE_NOTE = "date is the known storm date"

SAME_ADDRESS = r"(?<!not )(?<!not the )\bsame address\b[^.!?]{0,25}\bon file\b"
STORM_WEEKEND = r"\b(?:storm|hail)\b[^.!?]{0,40}\b(?:this|the|over the) weekend\b" \
                r"|\b(?:this|the|over the) weekend\b[^.!?]{0,40}\b(?:storm|hail)\b"
MAX_DAYS_AFTER_STORM = 3  # "this weekend" written later than this may mean another weekend


def read_policies(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    missing = [c for c in POLICY_COLUMNS if not rows or c not in rows[0]]
    if missing:
        raise ValueError(f"{path} is empty or missing columns: {', '.join(missing)}")
    return rows


def complete_address(claim, fields, email, policies):
    """The full address, or None unless policy, sender and every address part the email gives all agree."""
    row = find_policy_row(claim, policies) if claim["policy_number"] else None
    if not isinstance(row, dict) or not on_policy(email["from_name"], row):
        return None
    if fields["street"]:
        if not same_street(fields["street"], row["property_address"]):
            return None
    elif not re.search(SAME_ADDRESS, " ".join(email["body"].split()), re.IGNORECASE):
        return None
    for ours, theirs in (("city", "city"), ("state", "state"), ("zip", "zip_code")):
        if fields[ours] and fields[ours].casefold() != row[theirs].strip().casefold():
            return None
    return "{}, {}, {} {}".format(fields["street"] or row["property_address"], fields["city"] or row["city"],
                                  (fields["state"] or row["state"]).upper(), fields["zip"] or row["zip_code"])


def storm_day(email, storm_date):
    """The known storm date, if the email places the storm on that same weekend. Otherwise None."""
    storm = datetime.strptime(storm_date, "%d-%m-%Y").date()
    days = (datetime.fromisoformat(email["received_at"]).date() - storm).days
    text = " ".join(f"{email['subject']}. {email['body']}".split())
    if storm.weekday() >= 5 and 0 <= days <= MAX_DAYS_AFTER_STORM and re.search(STORM_WEEKEND, text, re.IGNORECASE):
        return storm_date
    return None


def complete(claim, reasons, fields, email, policies=None, storm_date=None):
    """Return (claim, reasons, notes) with any gap that could be filled, filled."""
    claim, reasons, notes = dict(claim), list(reasons), []
    gap = next((r for r in reasons if r.startswith(("address missing", "address is missing"))), None)
    if gap and policies:
        address = complete_address(claim, fields, email, policies)
        if address:
            claim["address"] = address
            reasons.remove(gap)
            notes.append(ADDRESS_NOTE)
    if storm_date and not fields["incident_date"]:
        day = storm_day(email, storm_date)
        if day:
            claim["incident_date"] = day
            reasons = [r for r in reasons if not r.startswith("date of incident missing")]
            notes.append(DATE_NOTE)
    return claim, reasons, notes
