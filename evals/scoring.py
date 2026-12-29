"""Compare extracted fields with the Clerk Answer Key."""
import csv
import re
from datetime import datetime

from claim_extractor.route_claim import ABBREVIATIONS

# What the extractor calls each field, and its column in the answer key.
KEY_COLUMNS = {"policy_number": "policy_number", "address": "property_address", "incident_date": "storm_date"}
FIELDS = tuple(KEY_COLUMNS)


def read_key(path):
    """The answer key as {email_id: row}. Stops if a needed column is missing or an id repeats."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    missing = [c for c in ("email_id", *KEY_COLUMNS.values()) if not rows or c not in rows[0]]
    if missing:
        raise ValueError(f"answer key is missing columns: {', '.join(missing)}. It has: {', '.join(rows[0] if rows else [])}")
    key = {row["email_id"].strip(): {f: row[c] for f, c in KEY_COLUMNS.items()} for row in rows}
    if len(key) != len(rows):
        raise ValueError("answer key repeats an email id")
    return key


def normalise(field, value):
    """Ignore differences in style only: capitals, spacing, punctuation, "Drive" for "Dr"."""
    value = (value or "").strip()
    if field == "policy_number":
        return re.sub(r"\s+", "", value).upper()
    if field == "address":
        words = re.sub(r"[^\w\s]", " ", value.casefold()).split()
        return " ".join(ABBREVIATIONS.get(w, w) for w in words)
    for style in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, style).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return value


def compare(extracted, expected):
    """{field: True if right}. A blank in the key means the right answer is blank."""
    return {f: normalise(f, extracted.get(f)) == normalise(f, expected[f]) for f in FIELDS}
