import unittest

from claim_extractor.route_claim import find_policy_row, route_claim

# Made-up data.
POLICY = {"policy_number": "HP-999999", "policyholder_name": "Pat Example", "co_insured_name": "Sam Sample",
          "property_address": "10 West Test Oak Drive", "city": "Plano", "state": "TX", "zip_code": "75000",
          "policy_status": "active", "coverage_start_date": "2020-01-01"}
CLAIM = {"policy_number": "HP-999999", "from_name": "Pat Example", "address": "10 W Test Oak Dr, Plano, TX 75000",
         "incident_date": "12-12-2026", "needs_review": "no", "reasons": ""}
SECOND = {**POLICY, "policy_number": "HP-999998"}  # same people, another policy
NONE_FILED, FILED, UNCHECKED = ({"already_filed": v} for v in ("no", "yes", "error: portal timed out"))

# (branch, expected route, expected reason, claim changes, policy list, phone match)
BRANCHES = [
    ("everything agrees", "file", "all check out", {}, [POLICY], NONE_FILED),
    ("co-insured sent it", "file", "all check out", {"from_name": "Sam Sample"}, [POLICY], NONE_FILED),
    ("matched a phone claim", "review", "already filed", {}, [POLICY], FILED),
    ("phone claim beats other problems", "review", "already filed", {"from_name": "X", "address": ""}, [POLICY], FILED),
    ("no number, name fits several", "review", "fits 2 policies", {"policy_number": ""}, [POLICY, SECOND], NONE_FILED),
    ("no number, name fits one", "review", "fits only HP-999999", {"policy_number": ""}, [POLICY], NONE_FILED),
    ("no number, name fits none", "review", "name is not on the policy list",
     {"policy_number": "", "from_name": "X"}, [POLICY], NONE_FILED),
    ("number not on list", "review", "number is not on the policy list", {"policy_number": "HP-111111"}, [POLICY], NONE_FILED),
    ("number listed twice", "review", "more than once", {}, [POLICY, POLICY], NONE_FILED),
    ("sender not on policy", "review", "not the policyholder or co-insured", {"from_name": "Lee Other"}, [POLICY], NONE_FILED),
    ("street differs", "review", "address differs", {"address": "11 W Test Oak Dr, Plano, TX 75000"}, [POLICY], NONE_FILED),
    ("ZIP differs", "review", "ZIP code differs", {"address": "10 W Test Oak Dr, Plano, TX 75001"}, [POLICY], NONE_FILED),
    ("address incomplete", "review", "missing or incomplete", {"address": "10 W Test Oak Dr, Plano"}, [POLICY], NONE_FILED),
    ("no storm date", "review", "storm date is missing", {"incident_date": ""}, [POLICY], NONE_FILED),
    ("policy lapsed", "review", "not in force", {}, [{**POLICY, "policy_status": "lapsed"}], NONE_FILED),
    ("cover began after storm", "review", "not in force", {}, [{**POLICY, "coverage_start_date": "2026-12-13"}], NONE_FILED),
    ("phone check failed", "review", "could not check", {}, [POLICY], UNCHECKED),
    ("extractor flagged it", "review", "flagged by the extractor",
     {"policy_number": "999999", "needs_review": "yes", "reasons": "no HP"}, [POLICY], NONE_FILED),
]


class RouteClaimTest(unittest.TestCase):
    def test_every_branch(self):
        for name, route, reason, changes, policies, phone_match in BRANCHES:
            with self.subTest(name):
                claim = {**CLAIM, **changes}
                got = route_claim(claim, find_policy_row(claim, policies), phone_match)
                self.assertEqual(got[0], route)
                self.assertIn(reason, got[1])

    def test_already_filed_reason_is_exact(self):
        self.assertEqual(route_claim(CLAIM, POLICY, FILED), ("review", "already filed"))

    def test_wrong_row_and_missing_phone_match(self):
        self.assertIn("different policy number", route_claim(CLAIM, SECOND, NONE_FILED)[1])
        self.assertIn("could not check", route_claim(CLAIM, POLICY, None)[1])

    def test_all_problems_are_listed(self):
        claim = {**CLAIM, "from_name": "Lee Other", "address": "1 Elm St, Plano, TX 75001"}
        self.assertEqual(route_claim(claim, POLICY, NONE_FILED)[1].count(";"), 2)

    def test_blank_co_insured_never_matches_blank_sender(self):
        policy = {**POLICY, "co_insured_name": ""}
        self.assertEqual(route_claim({**CLAIM, "from_name": ""}, policy, NONE_FILED)[0], "review")


if __name__ == "__main__":
    unittest.main()
