# Extraction accuracy: FAIL

85 of 90 fields right (94.4%). The target is 95%.

| Field | Right | Out of | Accuracy |
| --- | --- | --- | --- |
| policy_number | 30 | 30 | 100.0% |
| address | 27 | 30 | 90.0% |
| incident_date | 28 | 30 | 93.3% |
| **Overall** | **85** | **90** | **94.4%** |

25 of 30 emails are right on every field.

## Wrong fields

| Email | Field | Extracted | Answer key |
| --- | --- | --- | --- |
| HCE-014 | incident_date | (blank) | 2026-12-12 |
| HCE-016 | address | 722 Bluestem Way, Allen | 722 Bluestem Way, Allen TX 75013 |
| HCE-021 | address | (blank) | 5214 Brookview Dr, Plano TX 75093 |
| HCE-022 | address | 3417 Shadow Creek Dr, McKinney | 3417 Shadow Creek Dr, McKinney TX 75070 |
| HCE-025 | incident_date | (blank) | 2026-12-12 |

Run 2026-12-29 09:17 on `weekend_hail_claim_emails_12498c0df7dd426b97c1b259836de8c0.csv` with the answer key `Clerk Answer Key for the 30 Sample Claim Emails.csv`. Read from the emails alone.
