import csv
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from claim_extractor.__main__ import run
from claim_extractor.extractor import SYSTEM_PROMPT, ConfigError, ExtractionError, Extractor, parse_reply
from claim_extractor.validator import validate

# All people, addresses and policy numbers here are made up.
RECEIVED = "2026-12-13T09:00:00-06:00"  # a Sunday
TEXT = "Hail Saturday broke our roof. Policy HP-123456. 10 Test Oak Dr, Plano TX 75000."
GOOD = {"policy_number": "HP-123456", "street": "10 Test Oak Dr", "city": "Plano", "state": "TX",
        "zip": "75000", "incident_date": "12-12-2026", "date_phrase": "Saturday"}


def check(text=TEXT, **changes):
    return validate({**GOOD, **changes}, text, RECEIVED)


class ValidatorTest(unittest.TestCase):
    def assertFlag(self, expected, **kwargs):
        self.assertIn(expected, "; ".join(check(**kwargs)[1]))

    def test_clean(self):
        claim, reasons = check()
        self.assertEqual(reasons, [])
        self.assertEqual(claim, {"policy_number": "HP-123456", "incident_date": "12-12-2026",
                                 "address": "10 Test Oak Dr, Plano, TX 75000"})

    def test_policy_spelling_is_normalised(self):
        for raw in ("hp 123456", "HP123456", "hp-123456", "123456"):
            claim, reasons = check(text=TEXT.replace("HP-123456", raw), policy_number=raw)
            self.assertEqual((claim["policy_number"], reasons), ("HP-123456", []))

    def test_bad_policy(self):
        self.assertFlag("policy number missing", policy_number="")
        for raw in ("12345", "1234567", "HP-12345", "HP-1234567"):
            self.assertFlag("not in HP-XXXXXX", text=TEXT.replace("HP-123456", raw), policy_number=raw)
        self.assertFlag("does not appear", policy_number="HP-999999")
        # a truncated copy must not pass as the real number
        self.assertFlag("does not appear", text=TEXT.replace("HP-123456", "HP-1234567"))

    def test_bad_address(self):
        self.assertFlag("address missing", street="", city="", state="", zip="")
        self.assertFlag("missing state, zip", state="", zip="")
        self.assertFlag("PO box", text=TEXT + " PO Box 9", street="PO Box 9")
        self.assertFlag("not in a valid format", zip="7500")
        self.assertFlag("ZIP '75001' does not appear", zip="75001")
        self.assertFlag("two-letter", state="Texas")

    def test_bad_date(self):
        self.assertFlag("date of incident missing", incident_date="")
        for raw in ("2026-12-12", "12/12/2026", "31-11-2026", "1-12-2026"):
            self.assertFlag("not a valid DD-MM-YYYY", incident_date=raw)
        self.assertFlag("after the email", incident_date="19-12-2026")
        self.assertFlag("does not match", incident_date="11-12-2026")
        self.assertFlag("not backed", date_phrase="Friday")
        self.assertFlag("specific day", text=TEXT + " this weekend", date_phrase="this weekend")
        self.assertFlag("does not match", text=TEXT + " yesterday", date_phrase="yesterday",
                        incident_date="13-12-2026")


class ParseTest(unittest.TestCase):
    def test_readme_copy_of_the_prompt_is_current(self):
        readme = (Path(__file__).parent.parent / "README.md").read_text()
        self.assertIn(SYSTEM_PROMPT.strip(), readme)

    def test_fenced_json_and_nulls(self):
        reply = parse_reply("```json\n" + json.dumps({**GOOD, "zip": None}) + "\n```")
        self.assertEqual((reply["zip"], reply["city"]), ("", "Plano"))

    def test_bad_replies(self):
        for content in (None, "sorry", "{oops", '{"zip": "75000"}'):
            with self.assertRaises(ExtractionError):
                parse_reply(content)


class PipelineTest(unittest.TestCase):
    """Runs against a local stand-in for the model API."""

    def setUp(self):
        test = self
        self.requests, self.replies = [], []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.requests.append((self.path, self.headers["Authorization"], body))
                status, content = test.replies.pop(0)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.extractor = Extractor(f"http://127.0.0.1:{self.server.server_port}/v1", "test-key",
                                   "meta/muse-ember-1.1", backoff=0)
        self.email = {"email_id": "T-1", "received_at": RECEIVED, "from_name": "Test",
                      "from_email": "t@example.com", "subject": "hail", "body": TEXT}

    def run_one(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = run([self.email], self.extractor, Path(folder))[2]
            clean, flagged, combined = [
                list(csv.DictReader((saved / name).read_text().splitlines()))
                for name in ("claims.csv", "flagged_for_clerk.csv", "all_claims.csv")]
            self.assertEqual([r["needs_review"] for r in combined], ["no"] * len(clean) + ["yes"] * len(flagged))
            return clean, flagged

    def test_clean_claim_after_retry(self):
        self.replies = [(503, ""), (200, json.dumps(GOOD))]
        clean, flagged = self.run_one()
        self.assertEqual((len(clean), len(flagged)), (1, 0))
        path, auth, body = self.requests[0]
        self.assertEqual((path, auth, body["model"]),
                         ("/v1/chat/completions", "Bearer test-key", "meta/muse-ember-1.1"))
        self.assertIn("Sunday 13 December 2026", body["messages"][1]["content"])

    def test_unreadable_reply_is_flagged_not_dropped(self):
        self.replies = [(200, "no idea")]
        clean, flagged = self.run_one()
        self.assertEqual((len(clean), len(flagged)), (0, 1))
        self.assertIn("extraction failed", flagged[0]["reasons"])

    def test_second_run_keeps_the_first(self):
        self.replies = [(200, json.dumps(GOOD))] * 2
        with tempfile.TemporaryDirectory() as out:
            first = run([self.email], self.extractor, Path(out))[2]
            (first / "claims.csv").write_text("clerk notes")
            second = run([self.email], self.extractor, Path(out))[2]
            self.assertNotEqual(first, second)
            self.assertEqual((first / "claims.csv").read_text(), "clerk notes")

    def test_bad_key_stops_the_run(self):
        self.replies = [(401, "")]
        with self.assertRaises(ConfigError):
            self.run_one()


if __name__ == "__main__":
    unittest.main()
