# Test Cases

All manual inputs must be synthetic. These statuses describe only the local audit; they are not
live-production results.

| ID | Scenario | Expected result | Status |
|---|---|---|---|
| TC-01 | Load the homepage | Page loads and discloses hosted processing where applicable and simulated listings/referrals | PASS |
| TC-02 | Refuse storage consent once | Explain intake cannot continue; do not repeat the consent question | PASS |
| TC-03 | Refuse again, then send a fictional care detail | Keep intake stopped; do not retain the detail, create matches, or create a referral | PASS |
| TC-04 | Give consent and run the guided synthetic demo | Progress through intake and reach sample matches | PASS |
| TC-05 | Enter a long natural-language urgency answer with an explicit timing phrase | Extract urgency and advance to location instead of repeating urgency | PASS after fix |
| TC-06 | Select a sample provider and confirm the demo referral | Record a simulated result; clearly state no real provider or notification was contacted | PASS |
| TC-07 | Submit an empty provider application form | Browser required-field validation prevents submission | PASS; submission itself not tested |
| TC-08 | Use a 390 px viewport | Main landing page has no horizontal overflow | PASS |
| TC-09 | Reload local homepage and inspect console/network | No browser console errors or failed/HTTP-error requests on reload | PASS |
| TC-10 | Reload an active intake | UI should restore the session if resume is a product requirement | FAIL / known gap: returned to landing page |
| TC-11 | Use a physical microphone with permission granted/denied | Browser permission and speech behavior should be clear and recoverable | NOT TESTED on hardware |
| TC-12 | Exercise staff/provider actions | Require valid Auth0 user and appropriate permission | BLOCKED: no authorized test account |
| TC-13 | Send a live SMS/email or place a phone call | External integration delivers as configured | NOT TESTED |
| TC-14 | Run the complete telephony test module | Optional pipeline tests execute | BLOCKED: optional telephony dependency `loguru` is absent |
| TC-15 | Start the full Docker stack | Services become healthy and seed synthetic records | NOT TESTED in this audit |

Automated microphone tests cover permission denial, unavailable devices, stopping while listening,
unsupported browser APIs, a temporary granted media stream being stopped, and a speech-network
error fallback. See [test results](TEST_RESULTS.md) for commands and outcomes.
