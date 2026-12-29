import unittest

from claim_extractor.approval import extraction_problems
from claim_extractor.complete import ADDRESS_NOTE, DATE_NOTE, complete
from claim_extractor.validator import validate

# Made-up data.
POLICY = {"policy_number": "HP-123456", "policyholder_name": "Pat Example", "co_insured_name": "",
          "property_address": "10 Test Oak Drive", "city": "Plano", "state": "TX", "zip_code": "75000"}
FULL = "10 Test Oak Dr, Plano, TX 75000"


def extract(body, sender="Pat Example", received="2026-12-13T09:00:00-06:00", policies=(POLICY,),
            storm_date="12-12-2026", **found):
    fields = {**dict.fromkeys(("street", "city", "state", "zip", "incident_date", "date_phrase"), ""),
              "policy_number": "123456", **found}
    email = {"from_name": sender, "received_at": received, "subject": "claim", "body": f"Policy #123456. {body}"}
    claim, reasons = validate(fields, f"{email['subject']}\n{email['body']}", received)
    return (*complete(claim, reasons, fields, email, list(policies), storm_date), email)


class AddressTest(unittest.TestCase):
    part = {"street": "10 Test Oak Dr", "city": "Plano"}
    body = "10 Test Oak Dr, Plano."

    def test_state_and_zip_are_filled(self):
        claim, reasons, notes, email = extract(self.body, **self.part)
        self.assertEqual((claim["address"], notes), (FULL, [ADDRESS_NOTE]))
        self.assertFalse([r for r in reasons if "address" in r])
        noted = {**claim, "notes": ADDRESS_NOTE}
        self.assertEqual(extraction_problems(noted, email, POLICY)[0], [])
        # without the note, or with a different policy address, the approval check still objects
        self.assertTrue(extraction_problems(claim, email, POLICY)[0])
        self.assertTrue(extraction_problems(noted, email, {**POLICY, "zip_code": "75001"})[0])

    def test_any_disagreement_stays_flagged(self):
        for changes in ({"sender": "Sam Other"}, {"street": "11 Test Oak Dr"}, {"city": "Allen"}, {"zip": "75001"},
                        {"policies": ()}, {"policies": (POLICY, POLICY)}, {"policy_number": ""}):
            claim, reasons, notes, _ = extract(self.body + " 11 Test Oak Dr, Allen 75001", **{**self.part, **changes})
            self.assertNotIn(ADDRESS_NOTE, notes, changes)
            self.assertIn("address is missing", "; ".join(reasons), changes)

    def test_whole_address_only_when_the_email_says_it_is_the_one_on_file(self):
        for body, filled in (("Same address you have on file.", True), ("Same address as on file.", True),
                             ("It is not the same address you have on file.", False), ("Come any time.", False)):
            claim, _, notes, _ = extract(body)
            self.assertEqual((claim["address"] != "", ADDRESS_NOTE in notes), (filled, filled), body)


class DateTest(unittest.TestCase):
    def test_storm_weekend(self):
        for body in ("Hail damage from the storm this weekend.", "This weekend the hail broke our roof."):
            claim, reasons, notes, _ = extract(body)
            self.assertEqual((claim["incident_date"], notes), ("12-12-2026", [DATE_NOTE]))
            self.assertFalse([r for r in reasons if "date" in r])

    def test_unclear_dates_stay_flagged(self):
        storm = "Damage from the storm this weekend."
        for body, changes in (("I phoned on Saturday night about the hail.", {}), ("Hail damage. Call me this weekend.", {}),
                              (storm, {"storm_date": None}), (storm, {"storm_date": "09-12-2026"}),
                              (storm, {"received": "2026-12-20T09:00:00-06:00"}),
                              (storm, {"received": "2026-12-11T09:00:00-06:00"})):
            claim, reasons, notes, _ = extract(body, **changes)
            self.assertEqual((claim["incident_date"], notes), ("", []), body)
            self.assertIn("date of incident missing", "; ".join(reasons))

    def test_a_date_from_the_email_is_never_replaced(self):
        claim, _, notes, _ = extract("The storm this weekend. Hail Sunday.", incident_date="13-12-2026", date_phrase="Sunday")
        self.assertEqual((claim["incident_date"], notes), ("13-12-2026", []))


if __name__ == "__main__":
    unittest.main()
