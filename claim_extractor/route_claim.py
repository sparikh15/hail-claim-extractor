"""Decide whether a claim can be filed or needs a clerk. When in doubt, it goes to review."""
import re
from datetime import datetime

FILE, REVIEW = "file", "review"
ALREADY_FILED = "already filed"

ABBREVIATIONS = {
    "avenue": "ave", "boulevard": "blvd", "circle": "cir", "court": "ct", "drive": "dr", "highway": "hwy",
    "lane": "ln", "parkway": "pkwy", "place": "pl", "road": "rd", "street": "st", "terrace": "ter",
    "trail": "trl", "north": "n", "south": "s", "east": "e", "west": "w", "apartment": "apt",
}


def _words(text):
    return re.sub(r"[^\w\s]", " ", text.casefold()).split()


def same_name(a, b):
    """Same words in any order, so "Lindqvist, Erik" equals "Erik Lindqvist". Nicknames do not match."""
    return bool(_words(a)) and sorted(_words(a)) == sorted(_words(b))


def same_street(a, b):
    """Same words in the same order, treating "Drive" and "Dr" as equal."""
    short = lambda text: [ABBREVIATIONS.get(w, w) for w in _words(text)]
    return bool(_words(a)) and short(a) == short(b)


def on_policy(sender, policy_row):
    return any(same_name(sender, policy_row[c]) for c in ("policyholder_name", "co_insured_name"))


def _policy_digits(policy_number):
    match = re.fullmatch(r"(?:HP[\s-]*)?([0-9]{6})", policy_number.strip(), re.IGNORECASE)
    return match.group(1) if match else None


def find_policy_row(claim, policies):
    """Get route_claim's policy_row: one row, None if nothing fits, or a list if several do.

    Looks up by policy number, or by sender name when the email has no policy number.
    """
    if claim["policy_number"]:
        digits = _policy_digits(claim["policy_number"])
        rows = [p for p in policies if digits and _policy_digits(p["policy_number"]) == digits]
    else:
        rows = [p for p in policies if on_policy(claim["from_name"], p)]
    return rows if len(rows) > 1 else rows[0] if rows else None


def route_claim(claim, policy_row, phone_match):
    """Return ("file" or "review", reason).

    claim:       a row of all_claims.csv plus from_name, the email's sender
    policy_row:  the result of find_policy_row
    phone_match: the claim's row of existing_claim_matches.csv
    """
    # An existing claim settles it, whatever else is wrong.
    if phone_match and phone_match["already_filed"] == "yes":
        return REVIEW, ALREADY_FILED

    # Without exactly one policy there is nothing to compare against.
    if not claim["policy_number"]:
        if isinstance(policy_row, list):
            return REVIEW, f"no policy number, and sender name fits {len(policy_row)} policies"
        if policy_row is None:
            return REVIEW, "no policy number, and sender name is not on the policy list"
        return REVIEW, f"no policy number, sender name fits only {policy_row['policy_number']}, confirm with sender"
    if isinstance(policy_row, list):
        return REVIEW, "policy number is on the policy list more than once"
    if policy_row is None:
        return REVIEW, "policy number is not on the policy list"
    if _policy_digits(claim["policy_number"]) != _policy_digits(policy_row["policy_number"]):
        return REVIEW, "policy row is for a different policy number"

    # From here, collect every problem so the clerk sees them all at once.
    reasons = []
    if not on_policy(claim["from_name"], policy_row):
        reasons.append("sender is not the policyholder or co-insured")

    address = re.fullmatch(r"(.+), [^,]+, [A-Z]{2} ([0-9]{5})(?:-[0-9]{4})?", claim["address"])
    if not address:
        reasons.append("damage address is missing or incomplete")
    else:
        if not same_street(address.group(1), policy_row["property_address"]):
            reasons.append("damage address differs from the policy")
        if address.group(2) != policy_row["zip_code"].strip()[:5]:
            reasons.append("ZIP code differs from the policy")

    try:
        loss_date = datetime.strptime(claim["incident_date"], "%d-%m-%Y").strftime("%Y-%m-%d")
    except ValueError:
        reasons.append("storm date is missing or invalid")
    else:
        if policy_row["policy_status"].strip().lower() != "active" or policy_row["coverage_start_date"] > loss_date:
            reasons.append("policy was not in force on the storm date")

    if not phone_match or phone_match["already_filed"] != "no":
        reasons.append("could not check for an existing claim")
    if not reasons and claim["needs_review"] != "no":
        reasons.append("flagged by the extractor: " + claim["reasons"])

    if reasons:
        return REVIEW, "; ".join(reasons)
    return FILE, "policy, name, address, ZIP and date all check out, and no existing claim"
