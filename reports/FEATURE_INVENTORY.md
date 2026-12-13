# Feature Inventory

| Feature | Implementation/status | Notes and limits |
|---|---|---|
| Public landing page | Implemented; locally inspected | Discloses hosted AI processing where applicable and simulated providers/referrals |
| Guest family intake | Implemented; locally exercised | Guided state machine; typed input; storage consent required before care details |
| Consent refusal | PASS in tests and manual local check | Refusal stops intake; repeat refusal does not repeat the same question; later care details are not retained or matched |
| Intake extraction | Implemented; automated suite PASS | Rules are used as fallback; model use depends on deployment settings |
| Urgency answer parsing | Fixed in this audit; regression test PASS | Explicit urgency hints now survive the long-answer guard |
| Safety wording | Implemented | Not a monitoring, clinical triage, or emergency-response service |
| Care-category guidance | Implemented | Navigation guidance only; not a diagnosis or care plan |
| Provider matching | Implemented; synthetic demo exercised | Deterministic ranking over synthetic records; not real availability, distance, price, quality, or suitability |
| Simulated referral | Implemented; demo exercised | `mock_complete` is a demo result; no real provider or notification is contacted |
| Provider onboarding | UI and required-field validation inspected | Successful Auth0 sign-in/submission/review not tested; needs authorized accounts |
| Staff operations | Implemented behind permissions | Not tested with authorized staff account; do not infer production access from development mode |
| Saved family profiles | Backend/API feature documented and tests exist | Requires phone verification; live SMS and end-to-end account recovery not tested |
| Browser speech input | Implemented; automated mic tests PASS | English and browser-dependent; no physical microphone session was performed in this audit |
| Optional telephony | Optional integration, disabled by default | Telephony test module blocked by missing optional dependency; no Twilio call performed |
| Session refresh/resume | UI gap observed | Reload returns to landing page; no automatic session restore. Owner decision needed on expected behavior and client-side session ID storage |
| Responsive layout | Basic 390 px viewport check PASS | No horizontal overflow observed; not a full device/browser compatibility matrix |
| External services | Not tested | No live Groq, Auth0, Twilio, Resend, or provider contact was used |
