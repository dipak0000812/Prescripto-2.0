# Zenkai Project Architecture

## What the project does

Zenkai is a prototype for helping Indian families organize elder-care requirements. It guides a
family through a consent-led conversation, suggests a care category, ranks sample provider
records, and can record a simulated referral. It is not a clinical triage tool, emergency service,
verified provider directory, or real referral network.

## Main components

| Layer | Responsibility |
|---|---|
| React 19 + Vite frontend | Landing page, family chat, provider application, staff portal, and browser speech input |
| FastAPI backend | Session APIs, consent/state transitions, extraction, safety wording, matching, and referral APIs |
| Conversation engine | Application-owned state machine; optional model-assisted extraction/replies with rules and scripted fallbacks |
| Matching engine | Deterministic filtering/ranking from care needs, location, budget, and preferences |
| SQLAlchemy data layer | Sessions, messages, intake records, matches, referrals, and provider records |
| Provider seed data | 27 synthetic records in `data/providers.json`; not verified or real listings |
| Optional integrations | Local Ollama, hosted Groq, Auth0, Twilio Verify, Resend, and optional telephony |

```text
Family browser
  -> React UI / optional browser speech
  -> FastAPI session API
  -> consent gate and conversation state machine
  -> rule-based extraction or configured AI provider
  -> structured intake -> care guidance -> deterministic sample matching
  -> database persistence
  -> simulated referral in public-demo mode
```

## Consent and data boundaries

Storage consent gates collection of care details. Follow-up contact consent and provider-specific
sharing consent are separate choices. In production, referral coordination also requires phone
verification and staff review. Public-demo referrals are simulations and do not contact providers.

The local audit used loopback services, synthetic inputs, a session-only SQLite database, and
disabled hosted AI, email, telephony, and Auth0. The Render blueprint configures Groq for hosted
inference; therefore a hosted deployment must not be described as fully local or private.
Browser speech processing depends on browser implementation and is not guaranteed to be on-device.

## Deployment and runtime

The repository includes Docker Compose, Render, and Vercel configuration. The documented Docker
stack uses PostgreSQL, Ollama, FastAPI, and a Vite/Nginx frontend. The evaluation Render blueprint
uses production mode, hosted inference, synthetic demo providers, and simulated referrals.
Configuration files are not proof that external accounts, environment values, or a live deployment
are healthy; this local audit did not verify live deployment status.

See [the architecture reference](../docs/architecture.md), [API reference](../docs/api.md), and
[authentication and access guide](../docs/auth-and-access.md) for implementation details.
