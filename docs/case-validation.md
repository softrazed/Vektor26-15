# Case 15 validation

The sample farm uses synthetic records. Dates in the app are relative to the day the sample farm is created. The automated checks use a fixed farm date of 16 December 2026 so their inputs and results are repeatable.

## Signals and ranking

Higher scores appear first. Equal scores are ordered by the stable recommendation ID. The dashboard shows at most three actions, keeping confirmed actions in their original slots through the current day.

| Signal | Ranking rule | Confirmed result | Quality check |
| --- | --- | --- | --- |
| Planned promotion starting in zero to three days | Starts today at 100 points and loses 5 points per day until the start. | The promotion changes from planned to ready in the local farm records. | Check the start date and current promotion status. A sales uplift estimate requires additional data. |
| Lower sales over the last two completed seven-day windows | Requires records on at least three dates in each window and a drop of at least 20% in average units per recorded day. Score equals 65 plus one point per full 3% of decline, capped at 25 extra points. | The farmer's review note is saved to the product. | Check recorded days, unit totals, and the calculation. Missing days are excluded from the average. |
| Missing product description | 60 points if the product is in stock and 40 otherwise. | The entered description is saved. | Check that the description is still empty on confirmation. Conversion impact requires views and orders. |
| Too few days with sales records | 35 points when either sales window contains fewer than three days with records. | One sale for yesterday is added with quantity and revenue entered by the farmer. | Show the number of days in each window, state the forecast limits, and validate both inputs. |
| Repeat customers with no follow-up plan | 25 points when a segment contains repeat customers and its plan is empty. | The plan is stored in the segment. | Check that aggregate counts are consistent and that the plan is still empty. |

## Mandatory test cases

| Case | Synthetic input | Expected result | Observed result and discrepancies |
| --- | --- | --- | --- |
| Strong and urgent signal | Promotion planned for 17 December. Honey records show 16 units across 3 recent days versus 40 across 3 prior days. Another product has an empty description. | The promotion ranks first with a reason tied to the imminent start, followed by the observed sales decline and the empty description. | Passed. The promotion scored 95 and displayed the start date. The sales card scored 85 and showed a 60% decline in average units on days with records. The description card scored 60. No discrepancies observed. |
| Incomplete data | Young cheese has one recent sale and zero prior records. Decline the first recommendation to expose the next eligible action. | The cheese card shows the data gap and proposes collecting a record without forecasting sales. | Passed. The unit test verified the one-day and zero-day counts and the forecast limit. The API test confirmed that blank input left records untouched and that valid confirmation added exactly one sale. No discrepancies observed. |
| Cancel or lack of confirmation | Open the preview for a planned promotion and cancel. Then confirm in a separate attempt, including a retry of the same request. | Cancel leaves the promotion planned and the journal empty. Confirm changes it to ready, logs one entry, and keeps the slot for the day. | Passed. The frontend test observed only the initial GET when canceled. The PostgreSQL test observed no mutation before confirmation, exactly one journal entry after two concurrent confirmations, and a completed card in slot 1 until the next day. No discrepancies observed. |

Additional checks covered session handling, account isolation, input validation, suppression after dismissal, stale confirmation after a day rollover, and chat-history persistence. A live Luna request through the local frontend proxy returned an explanation of the promotion's priority and confirmation effect. The saved chat history matched the reply.

Recovery check. After dismissing all six eligible demo recommendations, Today had no cards and linked to the journal. Restoring dismissed recommendations returned the original three-card selection and kept all six dismissal entries. A separate PostgreSQL test confirmed that restoration preserves farm records and completed slots, and that dismissing a restored recommendation creates a new journal entry.
