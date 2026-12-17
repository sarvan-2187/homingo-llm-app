# Phone vs typed form: a small timing study

The scripted callers in `evals/calls` test the agent, not people. This study is the only honest way to
say anything about time saved. Nothing here has been run yet; no result is claimed until it is.

## What to measure

For each person, the same form (for example the seed-subsidy Tally form) filled two ways, in a random
order (a coin toss decides which comes first, so the second attempt is not always the easier one):

| Column | How |
|---|---|
| `person` | P1, P2, … (no names) |
| `smartphone_user` | yes / no |
| `first_method` | phone / typed |
| `phone_seconds` | from the first ring to the SMS receipt (the metrics page shows call length too) |
| `typed_seconds` | from opening the form link to pressing Submit, on the person's own phone |
| `phone_fields_right` / `typed_fields_right` | compared with the answers on a paper slip given beforehand |
| `typed_finished` | yes / no / needed help |
| `notes` | what went wrong |

Use the same made-up answers on a paper slip for both methods, never real personal data.

## How many

At least 8 people, half of them not used to smartphone forms. Fewer than that, and report each person
rather than an average.

## Reporting

Publish the table as `evals/study-YYYY-MM-DD.csv` with the median of each column and the number of
people, including anyone who gave up. Say who the people were (for example "8 classmates, 3 of
their parents") so nobody reads it as a field trial.

## Cost per application

Bolo does not record token counts yet. The metrics page shows AI requests per turn and turns per
call; multiply by the provider's price per request for a rough upper bound, and say it is an estimate.
