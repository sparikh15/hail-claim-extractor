"""Check which extracted claims are already filed in the Legacy Claims Portal. Read-only.

Start the portal first (python3 claim_extractor/claims_portal.py), then:
    .venv/bin/python -m claim_extractor.portal_match [output/<run folder>]
"""
import csv
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from .__main__ import write_csv

BASE_URL = "http://127.0.0.1:8009"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"

POLICY_FIELD = "#txtPolicyNo"
SEARCH_BUTTON = "#btnSearch"
RESULT_HEADERS = "#tblResults th"
RESULT_ROWS = "#tblResults tr:has(td)"  # the header row has only <th> cells, so it is skipped
MESSAGE = "#lblMessage"
ENTERED_BY = '#tblClaimDetail tr:has(th:text-is("Entered By")) td'

MATCH_COLUMNS = ("extracted_policy", "extracted_loss_date", "already_filed", "portal_loss_date", "portal_insured_name",
                 "portal_claim_number", "channel", "entered_by", "notes")

# already_filed is "yes", "no" or one of the errors below. Notes always starts with the matching detail.
MATCHED = "policy and loss date match"
NO_PORTAL_CLAIMS = "searched, no claims under this policy"
DATE_DIFFERS = "searched, no claim with this loss date"

# Common errors: the claim could not be checked. Keep in step with the README.
MISSING_POLICY = "error: missing policy number"
INVALID_POLICY = "error: invalid policy number"
MISSING_DATE = "error: missing loss date"
PORTAL_TIMEOUT = "error: portal timed out"
PORTAL_UNREACHABLE = "error: portal not reachable"
PORTAL_UNEXPECTED = "error: unexpected portal response"
ERROR_DETAILS = {
    MISSING_POLICY: "no policy number, not searched",
    INVALID_POLICY: "policy number is not in HP-XXXXXX format, not searched",
    MISSING_DATE: "policy has portal claims but the email gives no loss date to compare",
    PORTAL_TIMEOUT: "portal did not answer in time, not checked",
    PORTAL_UNREACHABLE: "could not open the portal, not checked",
    PORTAL_UNEXPECTED: "portal page was not in the expected layout, not checked",
}
PORTAL_ERRORS = (PORTAL_TIMEOUT, PORTAL_UNREACHABLE, PORTAL_UNEXPECTED)
NO_DATE_NOTE = "no specific date in email"


def clean_policy(policy):
    return "".join(policy.split()).upper()


def add_missing_prefix(policy):
    """Turn a bare six-digit policy number into HP-XXXXXX. Returns (policy, note)."""
    if re.fullmatch(r"[0-9]{6}", clean_policy(policy)):
        fixed = f"HP-{clean_policy(policy)}"
        return fixed, f"HP- added to policy number, email had {policy}"
    return policy, ""


def search_portal(page, policy):
    """Return every results row for one policy number. Does no matching."""
    policy = clean_policy(policy)
    if not policy:
        raise ValueError("cannot search for a blank policy number")
    page.goto(urljoin(BASE_URL, "/search"))
    page.locator(POLICY_FIELD).fill(policy)
    page.locator(SEARCH_BUTTON).click()
    # A fresh search page has neither of these, so one appearing means the search finished.
    page.locator(f"#tblResults, {MESSAGE}").wait_for()
    if page.locator(MESSAGE).count():
        message = page.locator(MESSAGE).inner_text().strip()
        if message != "No records found.":
            raise RuntimeError(f"unexpected portal message for {policy}: {message}")
        return []

    headers = [h.strip() for h in page.locator(RESULT_HEADERS).all_inner_texts()]
    results = []
    for row in page.locator(RESULT_ROWS).all():
        cells = dict(zip(headers, (c.strip() for c in row.locator("td").all_inner_texts())))
        results.append({
            "claim_number": cells["Claim No"],
            "policy": cells["Policy No"],
            "insured": cells["Insured"],
            "loss_date": cells["Loss Date"],
            "peril": cells["Peril"],
            "channel": cells["Channel"],
            "entered_by": cells.get("Entered By"),
            "link": row.locator("a").first.get_attribute("href"),
        })
    # Open detail pages only after the whole table is read, because this leaves the results page.
    for result in results:
        link = result.pop("link")
        if result["entered_by"] is None:
            page.goto(urljoin(BASE_URL, link))
            result["entered_by"] = page.locator(ENTERED_BY).inner_text().strip()
    return results


def portal_date_to_iso(text):
    return datetime.strptime(text, "%m/%d/%Y").strftime("%Y-%m-%d")


def portal_date_to_extracted(text):
    return datetime.strptime(text, "%m/%d/%Y").strftime("%d-%m-%Y")


def extracted_date_to_iso(text):
    """Convert DD-MM-YYYY. Returns None if the claim has no usable date."""
    try:
        return datetime.strptime(text, "%d-%m-%Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def is_already_filed(policy, loss_date, portal_row):
    """True only when the policy number and the loss date both agree. Names are never compared."""
    policy, day = clean_policy(policy), extracted_date_to_iso(loss_date)
    if not policy or day is None:
        return False
    return policy == clean_policy(portal_row["policy"]) and day == portal_date_to_iso(portal_row["loss_date"])


def check_claim(page, claim):
    """Search one claim. Returns its CSV line and every portal row as (row, counted)."""
    policy, prefix_note = add_missing_prefix(claim["policy_number"])
    loss_date = claim["incident_date"]
    checked, matches, extra = [], [], ""
    if not clean_policy(policy):
        filed = MISSING_POLICY
    elif not re.fullmatch(r"HP-[0-9]{6}", clean_policy(policy)):
        filed = INVALID_POLICY
    else:
        try:
            rows = search_portal(page, policy)
            checked = [(row, is_already_filed(policy, loss_date, row)) for row in rows]
        except PlaywrightTimeout as error:
            filed, problem = PORTAL_TIMEOUT, error
        except PlaywrightError as error:
            filed, problem = PORTAL_UNREACHABLE, error
        except (RuntimeError, KeyError, ValueError) as error:
            filed, problem = PORTAL_UNEXPECTED, error
        else:
            matches = [row for row, counted in checked if counted]
            if matches:
                filed, detail = "yes", MATCHED
            elif not rows:
                filed, detail = "no", NO_PORTAL_CLAIMS
            else:
                extra = " (" + ", ".join(f"{r['claim_number']} has {r['loss_date']}" for r in rows) + ")"
                if extracted_date_to_iso(loss_date) is None:
                    filed = MISSING_DATE
                else:
                    filed, detail = "no", DATE_DIFFERS
        if filed in PORTAL_ERRORS:
            print(f"  portal problem: {problem!r}")
    detail = ERROR_DETAILS.get(filed) or detail
    line = {
        "extracted_policy": policy,
        "extracted_loss_date": loss_date,
        "already_filed": filed,
        # Every date the policy search found, match or not, written like extracted_loss_date.
        "portal_loss_date": "; ".join(portal_date_to_extracted(row["loss_date"]) for row, _ in checked),
        # Used only to check the policy list, never to decide whether a claim is already filed.
        "portal_insured_name": "; ".join(row["insured"] for row, _ in checked),
        "portal_claim_number": "; ".join(m["claim_number"] for m in matches),
        "channel": "; ".join(m["channel"] for m in matches),
        "entered_by": "; ".join(m["entered_by"] for m in matches),
        "notes": "; ".join(n for n in (detail + extra, prefix_note, "" if loss_date else NO_DATE_NOTE) if n),
    }
    return line, checked


def find_claims_file(argument=None):
    if argument:
        return Path(argument) / "all_claims.csv"
    files = sorted(OUTPUT_DIR.glob("*/all_claims.csv"))
    if not files:
        sys.exit("Error: no extractor results found in output/.")
    return files[-1]


def main():
    claims_file = find_claims_file(sys.argv[1] if len(sys.argv) > 1 else None)
    with open(claims_file, newline="", encoding="utf-8") as handle:
        claims = list(csv.DictReader(handle))
    print(f"Loaded {len(claims)} claims from {claims_file}")

    lines = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(10_000)
        for claim in claims:
            print(f"\n{claim['email_id']}  policy={claim['policy_number'] or '(none)'}  "
                  f"loss date={claim['incident_date'] or '(none)'}")
            line, checked = check_claim(page, claim)
            for row, counted in checked:
                print("  " + " | ".join(row.values()) + f" | counted: {'yes' if counted else 'no'}")
            print(f"  already filed: {line['already_filed']} ({line['notes']})")
            lines.append(line)
        browser.close()

    searched = [l for l in lines if l["already_filed"] not in (MISSING_POLICY, INVALID_POLICY)]
    if searched and all(l["already_filed"] in PORTAL_ERRORS for l in searched):
        sys.exit("Error: every search failed, so nothing was saved. Is the portal running?")
    out_file = claims_file.parent / "existing_claim_matches.csv"
    write_csv(out_file, MATCH_COLUMNS, lines)
    print(f"\nSaved {len(lines)} rows to {out_file}")
    for outcome, count in Counter(l["already_filed"] for l in lines).items():
        print(f"  {count}  {outcome}")


if __name__ == "__main__":
    try:
        main()
    except (PlaywrightError, OSError) as error:
        sys.exit(f"Error: {error}")
