# Zenkai Product Handoff

Zenkai is a privacy-first elder-care navigation prototype for Indian families. It helps a
caregiver describe a situation by voice or text, understand possible care pathways, compare
synthetic provider listings, and prepare a structured referral summary.

## Product principles

- Keep the intake conversation warm, clear, and one question at a time.
- Preserve the deterministic conversation state machine and its existing API contracts.
- Treat the system as care navigation, not a medical diagnosis or emergency service.
- Use local Ollama inference for intake data and synthetic records for demos.
- Represent locations with six-digit Indian PIN codes and costs in INR.
- Clearly identify sample provider records and simulated referrals.

## Supported demo pathways

The sample catalog covers post-stroke home nursing, geriatric physiotherapy and neuro-rehab,
dementia and memory care, assisted senior living, and palliative support in Pune, Mumbai,
Bengaluru, and Delhi NCR. Demo families should use fictional details and avoid entering real
personal or medical information.

The guided walkthrough uses a fictional Kothrud, Pune case: a 76-year-old recovering after a
stroke, needing home nursing and Marathi physiotherapy near PIN code 411038, within a
₹35,000 monthly budget.

## Expected flow

1. Obtain storage consent and explain the limits of the service. Until consent is given, care
   details are not extracted or retained; declining explains that intake cannot continue.
2. Understand the care recipient, care needs, and urgency.
3. Collect the preferred city/PIN code, budget, and care preferences.
4. Confirm the summary and any follow-up permissions.
5. Show sample matches and offer a simulated referral handoff.

Provider availability, credentials, pricing, and contact details are not verified real-world
listings. Do not present sample matches as clinical recommendations.
