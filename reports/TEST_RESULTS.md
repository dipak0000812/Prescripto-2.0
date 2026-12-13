# Test Results

## Automated checks

| Check | Result |
|---|---|
| Backend pytest suite, excluding `test_telephony_pipeline.py` | **207 passed** |
| Focused urgency/extraction tests | **9 passed** |
| Ruff check on changed backend source and test | **Passed** |
| Ruff format check on changed backend source and test | **Passed** |
| Frontend `npm test` | **7 passed** |
| Frontend `npm run lint` | **Passed** |
| Frontend `npm run build` | **Passed**; Vite reports a 502.20 kB main chunk, above its 500 kB advisory threshold |

Pytest emitted one Starlette/httpx deprecation warning. The optional telephony module was excluded
because collection is blocked by the missing optional `loguru` dependency. It was not installed.

## Manual local checks

- **Consent refusal:** first and repeated refusal remained at the consent boundary. A later
  synthetic care detail was not persisted; care fields, matches, recommendations, and referrals
  remained empty.
- **Guided demo:** synthetic intake reached three sample matches; selecting a listing recorded a
  simulated referral. UI stated no real provider or notification was contacted.
- **Urgency fix:** a long answer containing an explicit timing phrase advanced from urgency to
  location once, without repeating the urgency prompt.
- **Provider page:** empty submission was stopped by native required-field validation. Successful
  account login and application review were not tested.
- **Responsive smoke check:** at 390 px CSS viewport width, body scroll width matched client width
  (375 px after the browser scrollbar); no horizontal overflow observed.
- **Browser console/network:** after local homepage reload, 0 console errors and 0 failed or
  HTTP-error requests were captured.
- **Local API health:** `GET /health` returned `ok / zenkai`.

The local audit used only synthetic values and loopback services. Hosted AI, real microphone
capture, Auth0, Twilio, Resend, real provider contact, Docker startup, and production deployment
were not verified. These results do not prove live deployment behavior, clinical safety, provider
quality, legal compliance, or production readiness.
