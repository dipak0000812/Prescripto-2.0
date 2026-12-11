# Matching weight sensitivity evaluation

The matching engine uses hand-set scoring weights for care, budget, location,
availability, preferences, and quality. Referral eligibility and any referral
payment are not scoring inputs. This offline analysis measures how rankings for
one Pune demo intake change when each remaining weight is adjusted by 20%.

Run from the `backend` directory:

```bash
python -m evaluation.matching_sensitivity
```

The report includes the baseline top three, rounded-score tie groups, top-three
overlap, and rank movement for each scenario. Scores are heuristic and rounded
before sorting, so ties can retain provider-file order. The evaluator does not
change application behavior or write to the database.

## Limits

- The bundled provider catalogue is synthetic. Its rankings cannot validate real
  provider suitability, availability, pricing, or quality.
- There is no caregiver-choice ground truth, so this is a sensitivity report,
  **not** an accuracy or preference-alignment score.
- The sensitivity range is an explicit analysis setting, not a statistically
  learned confidence interval.
- Provider profiles shown in the bundled data are synthetic demo records. A
  production match may use only an active listing approved by a staff reviewer.
- Removing the referral-payment weight removes a possible ranking incentive; it
  does not establish that the remaining hand-set weights are accurate.

To establish defensible weights, collect consented caregiver rankings against a
verified provider inventory and evaluate on held-out cases. Do not treat these
synthetic results as evidence of clinical validation.
