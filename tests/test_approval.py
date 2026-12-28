import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from claim_extractor.approval import NotApproved, approve, check_inputs, extraction_problems, require_approval
from claim_extractor.route_claim import route_claim

# Made-up data.
EMAIL = {"subject": "hail", "body": "Hail Saturday. Policy HP 999999. 10 Test Oak Dr, Plano TX 75000.",
         "received_at": "2026-12-13T09:00:00-06:00"}
CLAIM = {"email_id": "T-1", "policy_number": "HP-999999", "address": "10 Test Oak Dr, Plano, TX 75000",
         "incident_date": "12-12-2026", "from_name": "Pat Example"}
POLICY = {"policy_number": "HP-999999", "policyholder_name": "Pat Example", "co_insured_name": ""}


def check(claim=CLAIM, portal_name="", policy=POLICY):
    with redirect_stdout(StringIO()):
        return check_inputs([(claim, {"portal_insured_name": portal_name}, EMAIL)], [policy])


class CheckTest(unittest.TestCase):
    def test_good_inputs_pass(self):
        self.assertEqual(check(), [])
        self.assertEqual(check(portal_name="Example, Pat"), [])

    def test_wrong_details_block(self):
        for field, value, expected in (
            ("policy_number", "HP-999998", "policy number"),
            ("address", "11 Test Oak Dr, Plano, TX 75000", "11 Test Oak Dr"),
            ("address", "10 Test Oak Dr, Plano, TX 75001", "75001"),
            ("incident_date", "11-12-2026", "not a saturday"), ("incident_date", "19-12-2026", "after"),
        ):
            with self.subTest(value):
                claim = {**CLAIM, field: value}
                self.assertIn(expected, "; ".join(extraction_problems(claim, EMAIL)[0]))
                self.assertIn(expected, "; ".join(check(claim)))

    def test_missing_details_warn_and_the_claim_goes_to_review(self):
        policy = {**POLICY, "property_address": "10 Test Oak Drive", "zip_code": "75000", "policy_status": "active",
                  "coverage_start_date": "2020-01-01"}
        complete = {**CLAIM, "needs_review": "no", "reasons": ""}
        self.assertEqual(route_claim(complete, policy, {"already_filed": "no"})[0], "file")
        for field, value, expected in (("policy_number", "", "policy number"), ("address", "10 Test Oak Dr, Plano", "ZIP"),
                                       ("incident_date", "", "none extracted")):
            with self.subTest(field):
                claim = {**complete, field: value}
                wrong, missing = extraction_problems(claim, EMAIL)
                self.assertEqual(wrong, [])
                self.assertIn(expected, "; ".join(missing))
                self.assertEqual(route_claim(claim, policy, {"already_filed": "no"})[0], "review")

    def test_policy_list_mistakes_are_found(self):
        self.assertIn("different people", "; ".join(check(portal_name="Other, Lee")))
        self.assertIn("only 0 of 1", "; ".join(check(policy={**POLICY, "policyholder_name": "Lee Other"})))
        self.assertIn("no claim's policy number", "; ".join(check(policy={**POLICY, "policy_number": "HP-111111"})))


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.files = {"claims": self.folder / "claims.csv", "policy list": self.folder / "policies.csv"}
        for path in self.files.values():
            path.write_text("x")
            os.utime(path, (1000, 1000))

    def dry_run(self):
        (self.folder / "filing_run_log_2026-01-01_000000_dry_run.csv").write_text("x")

    def test_real_run_needs_approval_of_these_exact_files(self):
        self.dry_run()
        with self.assertRaisesRegex(NotApproved, "not approved yet"):
            require_approval(self.files, self.folder, [])
        approve("Owner", self.files, self.folder, [])
        require_approval(self.files, self.folder, [])  # allowed
        with self.assertRaisesRegex(NotApproved, "check failed"):
            require_approval(self.files, self.folder, ["problem"])
        self.files["policy list"].write_text("changed")
        with self.assertRaisesRegex(NotApproved, "changed since approval: policy list"):
            require_approval(self.files, self.folder, [])

    def test_approval_is_refused(self):
        with self.assertRaisesRegex(NotApproved, "dry run"):
            approve("Owner", self.files, self.folder, [])
        self.dry_run()
        with self.assertRaisesRegex(NotApproved, "check fails"):
            approve("Owner", self.files, self.folder, ["problem"])
        with self.assertRaisesRegex(NotApproved, "name"):
            approve(" ", self.files, self.folder, [])
        os.utime(self.files["claims"], (9e9, 9e9))  # changed after the dry run
        with self.assertRaisesRegex(NotApproved, "dry run"):
            approve("Owner", self.files, self.folder, [])
        self.assertFalse((self.folder / "approval.json").exists())


if __name__ == "__main__":
    unittest.main()
