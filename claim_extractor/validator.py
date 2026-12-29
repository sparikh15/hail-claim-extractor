"""Check extracted fields with plain Python. Anything doubtful becomes a reason for the clerk."""
import re
from datetime import datetime, timedelta

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
STATES = set("""AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH
NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY""".split())


def _squash(text):
    return " ".join(text.lower().split())


def _in_email(value, text):
    """True if value appears in the email as whole words, ignoring case and line breaks."""
    return re.search(r"(?<!\w)" + re.escape(_squash(value)) + r"(?!\w)", _squash(text)) is not None


def check_policy(raw, text):
    if not raw:
        return "", ["policy number missing"]
    if not _in_email(raw, text):
        return raw, [f"policy number '{raw}' does not appear in the email"]
    # Case, separator and a missing HP are cosmetic. A wrong digit count is not.
    match = re.fullmatch(r"(?:HP[\s-]*|#\s*)?([0-9]{6})", raw, re.IGNORECASE)
    if not match:
        return raw, [f"policy number '{raw}' is not in HP-XXXXXX format"]
    return f"HP-{match.group(1)}", []


def check_address(fields, text):
    street, city, state, zip_code = (fields[k] for k in ("street", "city", "state", "zip"))
    state = state.upper()
    address = ", ".join(p for p in (street, city, f"{state} {zip_code}".strip()) if p)
    missing = [k for k in ("street", "city", "state", "zip") if not fields[k]]
    if len(missing) == 4:
        return "", ["address missing"]
    reasons = [f"address is missing {', '.join(missing)}"] if missing else []
    if street and re.search(r"\bP\.?\s*O\.?\s*Box\b", street, re.IGNORECASE):
        reasons.append("address is a PO box, not a property")
    elif street and not re.fullmatch(r"\d+[A-Za-z]?(-\d+)?\s+\S.*", street):
        reasons.append(f"street '{street}' is not a house number and street name")
    if state and state not in STATES:
        reasons.append(f"state '{state}' is not a two-letter state code")
    if zip_code and not re.fullmatch(r"[0-9]{5}(-[0-9]{4})?", zip_code):
        reasons.append(f"ZIP '{zip_code}' is not in a valid format")
    for name, value in (("street", street), ("city", city), ("ZIP", zip_code)):
        if value and not _in_email(value, text):
            reasons.append(f"{name} '{value}' does not appear in the email")
    return address, reasons


def check_date(raw, phrase, text, received_at):
    if not raw:
        return "", ["date of incident missing or not a specific day"]
    try:
        if not re.fullmatch(r"[0-9]{2}-[0-9]{2}-[0-9]{4}", raw):
            raise ValueError
        day = datetime.strptime(raw, "%d-%m-%Y").date()
    except ValueError:
        return raw, [f"date '{raw}' is not a valid DD-MM-YYYY date"]
    received = datetime.fromisoformat(received_at).date()
    if day > received:
        return raw, [f"date {raw} is after the email was received"]
    if not phrase or not _in_email(phrase, text):
        return raw, [f"date {raw} is not backed by wording in the email"]
    words = phrase.lower()
    named = [d for d in WEEKDAYS if d in words]
    if named and WEEKDAYS[day.weekday()] not in named:
        return raw, [f"date {raw} does not match '{phrase}'"]
    if "yesterday" in words and day != received - timedelta(days=1):
        return raw, [f"date {raw} does not match '{phrase}'"]
    if "weekend" in words and not named and not re.search(r"\d", words):
        return raw, [f"'{phrase}' does not give a specific day"]
    return raw, []


def validate(fields, text, received_at):
    """Return (claim, reasons). An empty reasons list means the claim is clean."""
    policy, policy_reasons = check_policy(fields["policy_number"], text)
    address, address_reasons = check_address(fields, text)
    day, date_reasons = check_date(fields["incident_date"], fields["date_phrase"], text, received_at)
    claim = {"policy_number": policy, "address": address, "incident_date": day}
    return claim, policy_reasons + address_reasons + date_reasons
