import csv
import sqlite3
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import HTTPServer
from io import StringIO
from pathlib import Path
from unittest import mock

try:
    from claim_extractor import claims_portal, filing_run, portal_match
except ImportError:  # Playwright is only installed in .venv
    filing_run = None

# Made-up data.
POLICY = {"policy_number": "HP-999999", "policyholder_name": "Pat Example", "co_insured_name": "",
          "property_address": "10 Test Oak Drive", "city": "Plano", "state": "TX", "zip_code": "75000",
          "policy_status": "active", "coverage_start_date": "2020-01-01"}


def entry(number, **changes):
    claim = {"email_id": f"T-{number}", "policy_number": f"HP-99999{number}", "incident_date": "12-12-2026",
             "address": "10 Test Oak Dr, Plano, TX 75000", "needs_review": "no", "reasons": "",
             "from_name": "Pat Example", **changes}
    email = {"from_name": "Pat Example", "from_email": "t@example.com", "received_at": "", "subject": "hail",
             "body": "Hail broke our gutters."}
    return claim, {"already_filed": "no"}, email


@unittest.skipIf(filing_run is None, "Playwright not installed")
class FilingRunTest(unittest.TestCase):
    """Really submits claims, but to a throwaway portal with its own database."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        quiet = mock.patch.object(claims_portal.PortalHandler, "log_message", lambda *args: None)
        database = mock.patch.object(claims_portal, "DB_PATH", self.folder / "portal.db")
        for patch in (quiet, database):
            patch.start()
            self.addCleanup(patch.stop)
        claims_portal.init_db(False)
        server = HTTPServer(("127.0.0.1", 0), claims_portal.PortalHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = mock.patch.object(portal_match, "BASE_URL", f"http://127.0.0.1:{server.server_port}")
        address.start()
        self.addCleanup(address.stop)

    def file(self, entries, dry_run=False):
        out = Path(tempfile.mkdtemp(dir=self.folder))
        policies = [{**POLICY, "policy_number": f"HP-99999{n}"} for n in range(1, 5)]
        with redirect_stdout(StringIO()):
            paths = filing_run.run(entries, policies, out, dry_run)[:2]
        log, queue = (list(csv.DictReader(path.read_text().splitlines())) for path in paths)
        self.assertEqual([r["claim_id"] for r in log], [c["email_id"] for c, _, _ in entries])  # one line each
        self.assertEqual([r["claim_id"] for r in queue],
                         [r["claim_id"] for r in log if r["outcome"] in ("review", "failed")])
        return [(r["outcome"], r["claim_number_or_reason"]) for r in log]

    def portal_rows(self, policy):
        with sqlite3.connect(self.folder / "portal.db") as db:
            return db.execute("SELECT claim_no, insured_name, loss_date, peril, property_address FROM claims "
                              "WHERE policy_no = ?", (policy,)).fetchall()

    def test_submit_reads_the_claim_number_and_never_files_twice(self):
        (outcome, number), review = self.file([entry(1), entry(2, address="1 Wrong Pl, Plano, TX 75000")])
        self.assertEqual((outcome, review[0]), ("filed", "review"))
        self.assertEqual(self.portal_rows("HP-999991"),
                         [(number, "Example, Pat", "2026-12-12", "HAIL - GUTTERS", "10 Test Oak Drive, Plano, TX 75000")])
        self.assertEqual(self.portal_rows("HP-999992"), [])
        self.assertEqual(self.file([entry(1)]), [("review", "already filed")])
        self.assertEqual(len(self.portal_rows("HP-999991")), 1)

    def test_dry_run_submits_nothing(self):
        self.assertEqual(self.file([entry(1)], dry_run=True), [("dry run", "form filled, not submitted")])
        self.assertEqual(self.portal_rows("HP-999991"), [])

    def test_rejected_claim_is_failed_and_the_next_one_is_still_filed(self):
        create = claims_portal.create_claim

        def reject_first(form):
            if form["txtPolicyNo"] == "HP-999991":
                raise ValueError("Portal says no.")
            return create(form)

        with mock.patch.object(claims_portal, "create_claim", reject_first):
            first, second = self.file([entry(1), entry(2)])
        self.assertEqual(first, ("failed", "not filed: portal rejected the form: Portal says no."))
        self.assertEqual(second[0], "filed")

    def test_unconfirmed_submit_stops_filing(self):
        with mock.patch.object(claims_portal, "create_claim", lambda form: "SOMETHING ELSE"):
            first, second = self.file([entry(1), entry(2)])
        self.assertEqual(first[0], "failed")
        self.assertIn("check the portal before filing again", first[1])
        self.assertEqual(second[0], "failed")
        self.assertIn("not attempted", second[1])


if __name__ == "__main__":
    unittest.main()
