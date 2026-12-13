# Project Owner Guide

## Product boundary

Zenkai is a student care-navigation prototype, not a medical service, clinical triage system,
emergency service, verified directory, or production referral network. Seed listings and public
demo referrals are synthetic/simulated. Do not use it to make care decisions or handle real
personal or health information.

## Before any real pilot

1. **Privacy and inference:** confirm whether deployment uses local Ollama or hosted Groq, disclose
   data flows, review provider retention/terms, and validate transcript retention and deletion.
2. **Identity and access:** configure production Auth0, least-privilege provider/staff permissions,
   secure callback origins, and authorized test accounts. Never deploy development-principal
   behavior.
3. **Providers:** replace synthetic listings with manually verified organizations, registration
   evidence, service coverage, current availability, language, and pricing. Define a recurring
   review process.
4. **Referrals:** document the staff handoff, consent record, phone-verification requirement,
   escalation/contact procedures, and audit/status transitions. Do not describe a recorded status
   as proof of provider receipt.
5. **Messaging and telephony:** test Twilio Verify and Resend in a staging environment with
   synthetic accounts and authorized recipients. Telephony is optional, disabled by default, and
   not India-localized.
6. **Operations:** verify HTTPS, database backups and retention, log redaction, alerting, migrations,
   rate limits, incident response, and account offboarding. Do not put credentials in the
   frontend, source control, or reports.
7. **Clinical/legal review:** obtain qualified review of safety wording, emergency guidance,
   privacy notices, consent, data protection, and any intended real-world use. Automated tests are
   not clinical or compliance validation.
8. **Release gate:** run backend/frontend tests, review the exact diff, test staging end-to-end,
   verify deployment commit and health, then perform live checks with synthetic data only.

## Audit outcome

- Baseline repository: `main` at `c38b5866e50125d858960e9faa3a2bb76e4124f`.
- Local urgency extraction fix and regression test are uncommitted; existing changes in
  `frontend/src/App.tsx` and untracked storage directories were preserved.
- Local test results: 207 backend tests (telephony module excluded), 7 frontend tests, lint, build,
  and targeted Ruff checks passed.
- Known decision: the frontend does not restore an active session after refresh. Decide whether
  same-tab resume is desired before storing a session identifier client-side.
- No commit, push, deployment, secret inspection, or live-provider action was performed.

See the other files in this `reports` folder for the architecture, workflows, feature inventory,
test cases, detailed results, and bug report.
