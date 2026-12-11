# Matching and referrals

## Care-type guidance

Before matching, Zenkai suggests a primary care type and alternatives from
intake signals. This is navigation guidance, not a medical diagnosis or care
plan; families should confirm clinical needs with a qualified professional.

## Provider eligibility and ranking

Production matching includes only provider listings that are both active and
manually verified by an authorized Zenkai reviewer. The 27 bundled catalogue entries are synthetic sample data. They are explicitly
tagged **Synthetic sample · not verified** wherever shown, are never promoted to
verified records by seeding, and are excluded from matching in production unless
the application is explicitly running in public demo mode.
An application does not become public until a reviewer records how the
organization's registration was checked.

Hard filters exclude listings that are unavailable, exceed the stated budget,
do not provide the requested care type or language, violate a deal-breaker, or
fall outside the configured service radius. Location is currently estimated
from PIN-code prefixes; it is not a geocoded route distance.

Remaining matches are ranked with hand-set care, budget, location, availability,
preference, and quality factors. The weights are not learned or validated against
caregiver choices. Provider rating/quality fields in sample data are fictional.
Referral eligibility and referral payments are not score inputs, and referral
economics are not returned in match results. A match score is a heuristic, not
an accuracy, clinical-suitability, or outcome measure.

Run the offline sensitivity analysis from `backend`:

```bash
python -m evaluation.matching_sensitivity
```

It uses the synthetic catalogue and demonstrates ranking sensitivity only. It
does not validate matching quality. See [matching-sensitivity.md](matching-sensitivity.md).

## Provider onboarding and review

Provider staff submit organization contact details, service coverage, language,
pricing, and registration references through the provider application page.
The application is private to the applicant and authorized reviewers. Zenkai
does not automatically verify licenses or upload documents; staff must verify
the registration against an appropriate issuing source and record their review
notes before approving. Rejected or pending applications cannot appear in
family matches.

## Staff-assisted referral

1. A family selects a currently matched provider.
2. The family explicitly consents to sharing the relevant care summary and
   contact details with that provider.
3. In production, the caller's Indian mobile number must be verified through
   Twilio Verify. This verifies control of that phone number, not identity,
   medical authority, or legal capacity.
4. The referral enters the restricted staff queue as
   `pending_operator_review`. No provider is contacted automatically.
5. A staff member contacts the provider and records each status transition.
   `submitted_to_provider` means the staff member has actually handed off the
   consented summary; it is not an email, API, or appointment confirmation.

Every submitted referral includes an audit event. Staff can move referrals
through `contacted_provider`, `submitted_to_provider`, `provider_accepted`,
`provider_declined`, `completed`, or `cancelled`, subject to server-enforced
transitions. No provider-side login or automated institution integration is
implemented in this pilot.

The local development flow may record `mock_complete` for demo purposes. It
does not contact an institution. Production startup requires Auth0, PostgreSQL,
local Ollama, Alembic, and Twilio Verify configuration.
