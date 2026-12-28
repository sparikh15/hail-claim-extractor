"""Fill the claims portal's New Claim form for one claim that route_claim marked "file"."""
import os
import re
from datetime import datetime
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError

from . import portal_match
from .route_claim import FILE

SUBMIT_BUTTON = "Submit Claim"
MESSAGE = "#lblMessage"  # shown after submitting, never on a fresh form


class StopFiling(Exception):
    """Carrying on could do harm, so no more claims should be filed in this run."""


def open_page(page, path):
    page.goto(urljoin(portal_match.BASE_URL, path), wait_until="load")


def log_in(page):
    """Log in with the details from .env, but only if the portal asks for a password."""
    open_page(page, "/search")
    password_field = page.locator("input[type=password]")
    if not password_field.count():
        return
    username, password = os.environ.get("PORTAL_USERNAME"), os.environ.get("PORTAL_PASSWORD")
    if not username or not password:
        raise StopFiling("portal asked for a login, set PORTAL_USERNAME and PORTAL_PASSWORD in .env")
    # One attempt only, so a wrong password cannot lock the account.
    page.get_by_label(re.compile("user", re.IGNORECASE)).fill(username)
    password_field.fill(password)
    password_field.press("Enter")
    try:
        password_field.wait_for(state="detached")
        page.wait_for_load_state("load")
    except PlaywrightError:
        raise StopFiling("portal login failed, check PORTAL_USERNAME and PORTAL_PASSWORD in .env") from None


def portal_name(name):
    """The portal lists people as "Last, First"."""
    first, last = name.split()  # anything but two words raises ValueError, and the claim goes to review
    return f"{last}, {first}"


def form_values(claim, policy_row, peril):
    """What to enter, by field label. Everything about the insured comes from the policy list, not the email."""
    return {
        "Policy No:": policy_row["policy_number"],
        "Insured Name:": portal_name(policy_row["policyholder_name"]),
        "Loss Date (MM/DD/YYYY):": datetime.strptime(claim["incident_date"], "%d-%m-%Y").strftime("%m/%d/%Y"),
        "Property Address:": "{property_address}, {city}, {state} {zip_code}".format(**policy_row),
        "Peril:": peril,
    }


def file_claim(page, route, claim, policy_row, peril, dry_run=False):
    """Submit one claim and return its new claim number, or None in a dry run.

    Raises StopFiling if Submit was pressed but the result is unknown. Any other error means nothing was filed.
    """
    if route != FILE:
        raise ValueError("only claims that route_claim marked 'file' can be filed")

    open_page(page, "/claim/new")
    values = form_values(claim, policy_row, peril)
    for label, value in values.items():
        field = page.get_by_label(label, exact=True)
        if label == "Peril:":
            field.select_option(value)
        else:
            field.fill(value)
    page.get_by_label("Request Inspection:", exact=True).check()

    # Read the form back, so a field that did not take its value is never submitted.
    for label, value in values.items():
        shown = page.get_by_label(label, exact=True).input_value()
        if shown != value:
            raise ValueError(f"form shows '{shown}' in '{label}' instead of '{value}'")
    if dry_run:
        return None

    try:
        page.get_by_role("button", name=SUBMIT_BUTTON, exact=True).click()
        page.locator(MESSAGE).wait_for()
        page.wait_for_load_state("load")
        message = page.locator(MESSAGE).inner_text().strip()
        form_still_open = page.get_by_role("button", name=SUBMIT_BUTTON, exact=True).count() > 0
    except PlaywrightError:
        raise StopFiling("submitted but no confirmation seen, check the portal before filing again") from None
    confirmed = re.fullmatch(r"Claim (CLM-\d{2}-\d{5}) created\.", message)
    if confirmed:
        return confirmed.group(1)
    if form_still_open:  # the portal showed the form again with an error, so nothing was created
        raise ValueError(f"portal rejected the form: {message}")
    raise StopFiling(f"submitted but got an unexpected page ('{message}'), check the portal before filing again")
