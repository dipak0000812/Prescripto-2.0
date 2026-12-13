# User Workflows

Use only fictional names, contact details, and care situations when testing.

## Family or caregiver

1. Open the landing page and read the privacy and demo notice.
2. Choose **Watch Guided Demo** for the synthetic walkthrough, or **Start Care Intake** for a
   typed conversation. Browser speech is optional and browser-dependent.
3. Answer the storage-consent question. If you decline, the intake stops; do not enter care details.
4. If you consent, describe the care need and answer the guided questions about timing, location,
   budget, preferences, decision-making, contact, and follow-up.
5. Review the structured summary and continue to the sample care guidance and provider matches.
6. Selecting a sample provider is not a real booking. In public-demo mode, confirming creates a
   simulated referral only; no provider or notification is contacted.
7. Provider sharing is a separate consent step. In configured production, a consented request is
   for staff-assisted coordination, not automatic provider contact.

## Provider applicant

1. Open **For Providers** / **Provider onboarding**.
2. Sign in with an existing Zenkai/Auth0 account that has provider-applicant access.
3. Submit organization, service, coverage, language, pricing, and registration-reference details.
4. Wait for an authorized reviewer to verify and decide the application.

There is no self-service account creation in the portal. The audit did not have an authorized
provider test account, so successful sign-in, submission, and review were not tested.

## Staff user

1. Sign in with an owner-provisioned Auth0 account and assigned least-privilege permissions.
2. Review provider applications or consented referrals only when the corresponding permission is
   present.
3. Verify provider registration through an appropriate issuing source and record review notes.
4. Coordinate referrals manually and record status changes. Do not treat a database status as
   proof that a provider received or accepted a referral.

No authorized staff account was available during this audit; privileged workflows were not tested.
Do not use the development-only local principal to claim production authorization works.

## Known interaction limitation

After reloading an active family conversation, the UI returned to the landing page instead of
restoring the conversation. The backend has a session snapshot endpoint, but the UI does not
currently resume the session. See [the bug report](BUG_REPORT.md).
