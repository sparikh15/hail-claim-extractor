import unittest
from pathlib import Path
from unittest import mock

try:
    from claim_extractor import portal_match as pm
except ImportError:  # Playwright is only installed in .venv
    pm = None

# Made-up data.
ROW = {"claim_number": "CLM-T-1", "policy": "HP-999999", "insured": "Example, Pat", "loss_date": "03/04/2026", "peril": "HAIL - ROOF",
       "channel": "PHONE", "entered_by": "TESTER"}


@unittest.skipIf(pm is None, "Playwright not installed")
class PortalMatchTest(unittest.TestCase):
    def check(self, policy="HP-999999", day="04-03-2026", rows=(ROW,), error=None):
        with mock.patch.object(pm, "search_portal", return_value=list(rows), side_effect=error) as search, \
                mock.patch("builtins.print"):
            line, _ = pm.check_claim(None, {"policy_number": policy, "incident_date": day})
        return line, search

    def test_match_needs_policy_and_date(self):
        self.assertEqual(self.check()[0]["portal_claim_number"], "CLM-T-1")
        self.assertEqual(self.check(day="03-04-2026")[0]["already_filed"], "no")  # day and month swapped
        self.assertFalse(pm.is_already_filed("HP-999998", "04-03-2026", ROW))

    def test_yes_no_and_every_error(self):
        cases = (
            ("yes", pm.MATCHED, {}),
            ("no", pm.NO_PORTAL_CLAIMS, {"rows": ()}),
            ("no", pm.DATE_DIFFERS, {"day": "05-03-2026"}),
            (pm.MISSING_POLICY, None, {"policy": ""}),
            (pm.INVALID_POLICY, None, {"policy": "HP-12345"}),
            (pm.MISSING_DATE, None, {"day": ""}),
            (pm.PORTAL_TIMEOUT, None, {"error": pm.PlaywrightTimeout("x")}),
            (pm.PORTAL_UNREACHABLE, None, {"error": pm.PlaywrightError("x")}),
            (pm.PORTAL_UNEXPECTED, None, {"error": KeyError("Loss Date")}),
        )
        self.assertEqual({c[0] for c in cases} - {"yes", "no"}, set(pm.ERROR_DETAILS))
        for filed, detail, kwargs in cases:
            line, search = self.check(**kwargs)
            self.assertEqual(line["already_filed"], filed)
            self.assertTrue(line["notes"].startswith(detail or pm.ERROR_DETAILS[filed]), line["notes"])
            self.assertEqual(bool(line["portal_claim_number"]), filed == "yes")
            self.assertEqual(search.called, filed not in (pm.MISSING_POLICY, pm.INVALID_POLICY))

    def test_readme_lists_every_error(self):
        readme = (Path(__file__).parent.parent / "README.md").read_text()
        for error in pm.ERROR_DETAILS:
            self.assertIn(f"`{error}`", readme)

    def test_portal_loss_date_is_what_the_search_found(self):
        self.assertEqual(self.check()[0]["portal_loss_date"], "04-03-2026")
        self.assertEqual(self.check(day="05-03-2026")[0]["portal_loss_date"], "04-03-2026")  # found, not a match
        self.assertEqual(self.check(rows=())[0]["portal_loss_date"], "")
        self.assertEqual(self.check(rows=(ROW, {**ROW, "loss_date": "07/08/2026"}))[0]["portal_loss_date"],
                         "04-03-2026; 08-07-2026")

    def test_prefix_added_only_to_six_digits(self):
        line, search = self.check(policy="999999")
        self.assertEqual(search.call_args[0][1], "HP-999999")
        self.assertEqual((line["already_filed"], line["extracted_policy"]), ("yes", "HP-999999"))
        self.assertIn("email had 999999", line["notes"])
        for policy in ("99999", "9999999", "HP-999999", "AB-999999"):
            self.assertEqual(pm.add_missing_prefix(policy), (policy, ""))


if __name__ == "__main__":
    unittest.main()
