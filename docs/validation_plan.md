# Validation plan

**Question:** can this agent be trusted to file hail claims, and what should happen first?

The three checks below were run on the 30 made-up sample emails. Next steps cover what the sample cannot show.

## What must be true

| Check | Bar | How it is measured |
| --- | --- | --- |
| Field accuracy | At least 95% of all fields | promptfoo suite, against the clerk's answer key |
| Duplicates filed | 0 | Each filed claim compared with every other claim in the portal |
| Doubtful emails sent to a clerk | 100% | Filing log and clerk queue, against the key's `routed_to_review` rows |

## 1. Field accuracy

Each of the 30 emails goes through the real extractor. Three fields are scored, 90 in all:

- **Policy number:** the same `HP-` number. Capitals and spaces are ignored.
- **Address:** the same street, city, state and ZIP. Capitals and punctuation are ignored, and "Drive" equals "Dr".
- **Storm date:** the same day, whatever the format.
- **Blanks:** if the key is blank, only a blank is right. If the model gives no answer, all three fields are wrong.

The suite stops before sending any email if the emails and key cover different claims, or if the key has an unexpected
blank. It is run twice: with the policy list and storm date, and from the emails alone, so that filled-in values cannot
hide what the model missed.

## 2. Duplicates

Measured in the filing run, not in promptfoo, because it depends on what is in the portal at that moment. A duplicate has
the same policy number and loss date as another claim.

- **Before filing:** the agent searches the portal once for every claim with a policy number, and again just before filing.
- **After filing:** each filed claim is looked up by its claim number and compared with every other portal claim. This step
  was done by hand and is not automated. The filing log has no loss date, so the portal is needed.

## 3. Doubtful emails

The key marks 8 emails for review. Each must be in the clerk queue once, not filed, and have the right reason: missing
policy number, name mismatch or existing claim.

## Checks on the checks

- **Read the scoring code** in `evals/scoring.py`. A rule that is too forgiving hides misses.
- **Break it on purpose:** blanking a cell in a copy of the key stops the suite and names the cell.
- **Run it again:** the model's answers can change, so one score is not enough.
- **Search the logs** for errors, failures, timeouts and skipped emails, and confirm 30 of 30 were scored.
- **Check by hand** any claim with a note that its address or date was filled in.

## Not covered

- Damage type is not scored by the suite. It was checked against the key only for the 12 filed claims.
- Accuracy on new emails, the portal login, and the insurer's own portal.

## Next steps

1. **Fresh emails:** score at least one new batch with its own answer key, without changing the extractor first.
2. **Supervised dry run** on real emails, under the conditions in the [sign-off note](sign_off.md). A clerk checks every
   result, searches the portal for duplicates by hand and files the claims.
3. **One supervised claim** on the insurer's own portal, including the login.
4. **Automatic filing** only if step 1 scores at least 95%, steps 2 and 3 find no wrong or duplicate claim, and the owner
   signs off again.
