# Zenkai

### Privacy-aware elder-care navigation for Indian families

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)

Zenkai is a student prototype for helping families organize elder-care needs through a guided
text or browser-voice conversation. It collects structured intake details, suggests a care
category, ranks matching providers, and supports a consented, staff-reviewed in-app referral
workflow when Auth0 and approved provider accounts are configured. The public demo records only a
**simulated referral**. The conversation is guided by an application-owned state machine; the
language model assists with extraction and responses, with rule-based fallbacks.

**This is not a medical service, emergency service, verified provider directory, or production
referral network.** Public-demo provider entries are fictional sample data. In configured
non-demo mode, an authorized reviewer can place a consented request in an approved provider's
authenticated Zenkai inbox; this does not send an email, make a call, or book care. Project
provenance and licensing status are described in [ATTRIBUTION.md](ATTRIBUTION.md).

---

## Table of Contents

- [Problem](#problem)
- [Approach](#approach)
- [Project Status](#project-status)
- [System Architecture](#system-architecture)
- [Conversation Flow](#conversation-flow)
- [Structured Intake and Consent](#structured-intake-and-consent)
- [Provider Matching](#provider-matching)
- [Safety Boundary](#safety-boundary)
- [What This Prototype Does and Does Not Cover](#what-this-prototype-does-and-does-not-cover)
- [Tech Stack](#tech-stack)
- [Sample Provider Data](#sample-provider-data)
- [Documentation](#documentation)
- [Current Verification](#current-verification)
- [Local Setup](#local-setup)
- [Project Structure](#project-structure)
- [Privacy and Safety Design](#privacy-and-safety-design)
- [Team](#team)
- [References and Attribution](#references-and-attribution)
- [License](#license)

---

## Problem

Families arranging care for an older adult may need to compare several kinds of support, such as
home nursing, rehabilitation, memory care, assisted living, or hospice support. They also need to
communicate care needs, timing, location, budget, language preferences, and consent to follow-up.

Zenkai demonstrates a guided way to gather those details in a conversation rather than asking a
family to navigate a long intake form. It is a navigation prototype, not a clinical assessment or
a substitute for contacting qualified care professionals.

## Approach

The application separates conversation flow from language generation:

1. **Guided intake** — a finite-state conversation flow gathers care-recipient, care, safety,
   timing, location, financial, preference, decision-maker, contact, and consent details.
2. **Field extraction** — Ollama can assist with web-chat extraction when enabled. State-aware
   rules provide a fallback; the application remains responsible for required fields and
   transitions.
3. **Care recommendation and matching** — application logic suggests a care category and ranks
   the seeded sample providers using care fit, budget, location, availability, preferences,
   quality, and referral eligibility.
4. **Referral workflow** — public demo confirmation creates a mock completion record. In
   configured non-demo mode, a consented request enters reviewer triage; an authorized reviewer
   assigns an approved provider and sends the summary to that provider's authenticated Zenkai
   inbox. This in-app handoff does not send email or make a call, and the provider must refresh
   their inbox to see updates.

The default local Docker setup uses Ollama with `llama3.2:3b`. Groq is also configurable for
deployments. Using a hosted model means the relevant prompt context is sent to that provider; see
[Privacy and Safety Design](#privacy-and-safety-design) before enabling it.

## Project Status

| Area | Status |
|---|---|
| Guided conversation state machine and structured intake | Implemented |
| Consent gates for storage, follow-up, and sharing with a selected provider | Implemented in the conversation workflow |
| Rule-based extraction and optional Ollama-assisted web conversation | Implemented with scripted fallbacks |
| Care-category recommendation and deterministic provider ranking | Implemented |
| PostgreSQL persistence, Alembic migration, and startup seeding in Docker Compose | Configured |
| Indian sample provider catalog | 27 fictional records; not independently verified |
| Browser speech input | Uses the Web Speech API when available; recognition is configured for English (`en-US`) |
| Voice telephony | Optional integration; disabled by default and not localized for Indian telephony |
| Auth0-protected reviewer assignment and provider referral inbox | Implemented; requires tenant configuration, the required permission claims, and an approved verified provider account |
| Render, Vercel, Neon, and Groq deployment files | Configuration is present; deployment requires external accounts, secrets, and environment setup |
| Independent provider credential checks, clinical validation, and outbound email/phone provider contact | Not provided by the application; reviewers must verify credentials and no external contact is sent |

## System Architecture

```mermaid
flowchart LR
    Browser[React + TypeScript web app]
    Speech[Browser Web Speech API]
    API[FastAPI]
    Conversation[Conversation service]
    State[Guided state machine]
    Extract[Ollama-assisted extraction or rules]
    Match[Care recommendation and provider matching]
    Seed[data/providers.json]
    DB[(PostgreSQL 16)]
    Ollama[Ollama: llama3.2:3b]
    Groq[Optional hosted Groq API]

    Browser --> Speech
    Browser -->|REST and SSE| API
    API --> Conversation
    Conversation --> State
    Conversation --> Extract
    Extract --> Ollama
    Extract --> State
    Conversation --> Match
    Seed --> DB
    Match --> DB
    Conversation --> DB
    Extract -. optional deployment configuration .-> Groq
```

In the default Docker stack, PostgreSQL and Ollama run as services with persistent named volumes.
The backend runs Alembic migrations and seeds the provider records before its health check passes.
Provider seed records are upserted by ID, so startup seeding can be repeated without duplicating
those records.

## Conversation Flow

```mermaid
sequenceDiagram
    participant Family
    participant Web as React web app
    participant API as FastAPI
    participant Flow as Conversation and state machine
    participant Model as Ollama or scripted fallback
    participant DB as PostgreSQL

    Family->>Web: Describe care needs by text or supported browser speech
    Web->>API: Create session and send messages
    API->>Flow: Extract fields and evaluate current state
    Flow->>DB: Save session, messages, and structured intake
    Flow->>Model: Generate or stream a response when configured
    Model-->>Flow: Reply, or scripted fallback
    Flow->>DB: Save response and matching results
    API-->>Web: State, response, matches, and care recommendation
    Family->>Web: Select a sample provider and confirm
    Web->>API: Record simulated referral
    API->>DB: Save referral with mock status
```

The API exposes `/health`, `/sessions`, `/demo/script`, and operator and optional telephony
routes. Session messaging supports regular JSON responses and server-sent events (SSE). See
[the API reference](docs/api.md) for request and response details.

## Structured Intake and Consent

The intake schema covers caller and care-recipient details, care needs, urgency, location,
financial constraints, preferences, decision-makers, safety indicators, and consent. The
application-owned state machine controls which stage is active and which details are still
required; the model does not decide the next stage.

Consent is represented separately for storing information, contact for follow-up, and sharing
information with a selected provider. The demo workflow should use synthetic details only.

## Provider Matching

The matching engine first excludes providers that fail configured requirements such as care type,
budget, language preference, or geographic radius. Remaining candidates are scored and ranked,
with strengths and concerns returned as explanations. The API returns up to three top matches.

The score is a software ranking over the sample records, not a clinical quality assessment. The
provider records, their availability, pricing, ratings, and referral fields are fictional and
must not be treated as real-world information.

## Safety Boundary

- Zenkai does not diagnose, prescribe, or provide medical treatment recommendations.
- Zenkai is not an emergency service. When the prototype detects possible immediate danger, its
  response directs the user to call **112** or **108**; it cannot dispatch help.
- A match is not a verification of provider credentials, current availability, suitability, or
  price.
- A referral record is a local simulation (`mock_complete`), not a referral sent to a care center.
- Do not use the project to make medical decisions or to handle real patient data.

## What This Prototype Does and Does Not Cover

| Included in the prototype | Not provided |
|---|---|
| Guided conversational collection of elder-care requirements | Diagnosis, treatment advice, or clinical triage |
| Structured fields, completion tracking, and missing-field checks | Verified provider listings or independently checked credentials |
| PIN-code, budget, care-type, and provider-language matching inputs | Guaranteed distance, live availability, or real prices |
| Rule-based safety indicators and emergency wording | Emergency monitoring, dispatch, or clinical escalation service |
| Public demo select-provider simulation; configured non-demo staff review and in-app provider handoff | Email, SMS, telephone contact, or appointment booking with providers |
| English browser speech where the browser supports the Web Speech API | A multilingual voice assistant or guaranteed on-device speech recognition |
| Local Ollama mode and configurable Groq integration | A claim that hosted-model mode keeps prompts on the local machine |

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Web Speech API |
| API | Python 3.12, FastAPI, Pydantic |
| Database | PostgreSQL 16, SQLAlchemy, Alembic |
| Local language model | Ollama, default model `llama3.2:3b` |
| Optional hosted language model | Groq, configured through environment variables |
| Optional telephony dependencies | Twilio and Pipecat; feature is disabled by default |
| Local orchestration | Docker Compose, PostgreSQL, Ollama, FastAPI, Nginx-served frontend |
| Tests and checks | pytest, oxlint, TypeScript compiler, Vite build |

## Sample Provider Data

`data/providers.json` contains **27 fictional sample records** across Pune, Mumbai, Bengaluru,
New Delhi, Gurugram, and Thane. The records cover home care, skilled nursing, memory care,
assisted living, and hospice categories, with English, Hindi, and Marathi language tags present
in the dataset. These are sample records for software testing and demonstration; they are not a
real or verified directory.

The guided demo is a synthetic Kothrud, Pune scenario for post-stroke home-care navigation. It
uses PIN code `411038` and a stated monthly budget of ₹35,000. The script is in
[`data/demo_script.json`](data/demo_script.json).

## Documentation

| Document | Subject |
|---|---|
| [Quick start](docs/quick-start.md) | Docker startup, source development, and test commands |
| [Architecture](docs/architecture.md) | Application components, persistence, and request flows |
| [Conversation engine](docs/conversation-engine.md) | State machine, extraction, and consent handling |
| [Matching and referrals](docs/matching-and-referrals.md) | Ranking, explanations, and simulated referral flow |
| [API reference](docs/api.md) | HTTP endpoints and payloads |
| [Deployment guide](docs/deploy-public-demo.md) | Render, Vercel, Neon, and Groq configuration |
| [Pilot deployment](docs/pilot-deployment.md) | Private Ollama, Twilio Verify, Auth0, Resend, and real-family pilot requirements |
| [Access and retention](docs/auth-and-access.md) | Guest sessions, 90-day saved profiles, Auth0 permissions, and notifications |
| [Telephony](docs/telephony.md) | Optional Twilio/Pipecat setup and limitations |
| [Roadmap](docs/roadmap.md) | Current project scope and known gaps |
| [Security policy](SECURITY.md) | Demo safety and security reporting |
| [Attribution](ATTRIBUTION.md) | Project provenance and licensing status |

## Current Verification

The backend suite was verified with **207 passing tests** while excluding
`tests/test_telephony_pipeline.py`, which needs the optional telephony dependencies. The frontend's
**7 tests**, `npm run lint`, and `npm run build` checks also passed; Vite reports an advisory that
the main JavaScript bundle is just over 500 kB. These checks do not verify live Twilio or Resend
delivery. This is project-test evidence, not clinical validation, an independent security audit,
or proof that a cloud deployment is operational.

## Local Setup

The simplest evaluation setup uses Docker Desktop. From the repository root:

```powershell
docker compose up -d
```

On first startup Docker downloads the Ollama image and `llama3.2:3b` model. Wait for the services
to become healthy, then open:

- Web app: <http://127.0.0.1:5173>
- API health: <http://127.0.0.1:8002/health>

Choose **Watch Guided Demo** to run the synthetic Pune scenario. PostgreSQL and Ollama data use
persistent named volumes. `docker compose down` stops the services without deleting those
volumes; `docker compose down -v` removes them.

To run the checks from source after installing the project's dependencies:

```powershell
Set-Location backend
python -m pytest -q --ignore=tests/test_telephony_pipeline.py

Set-Location ..\frontend
npm ci
npm run lint
npm run build
```

The telephony test is excluded above because the default development dependencies do not include
the optional `telephony` extra defined in `backend/pyproject.toml`.

### Optional Groq configuration

The default Docker configuration uses local Ollama. To configure Groq, copy `.env.example` to
`.env`, set `LLM_PROVIDER=groq` and `GROQ_API_KEY`, and set `ENABLE_OLLAMA=false`. Keep the key
server-side. In Groq mode, conversation context used for model responses is sent to Groq; do not
use real personal or health information with this demo configuration.

For source development, deployment variables, or production-like configuration, follow the
[quick-start](docs/quick-start.md) and [deployment guide](docs/deploy-public-demo.md).

## Project Structure

```text
backend/
  app/
    agent/        Conversation state machine, prompts, care recommendation, and safety
    api/          Session, demo, operator, and optional telephony routes
    db/           SQLAlchemy models, database engine, and migration helper
    matching/     Provider filtering, scoring, and ranking
    models/       Structured intake and domain models
    security/     Log-redaction helpers
    services/     Conversation, extraction, model clients, and provider loading
    voice/        Optional telephony voice pipeline
  alembic/        Versioned database migration
  tests/          Backend pytest suite
data/
  demo_script.json
  providers.json  Fictional demonstration provider records
docs/             Project and deployment documentation
frontend/
  src/            React application, landing page, chat, and browser speech helpers
  public/         Static frontend assets
scripts/          Development, migration, demo, lint, and test helpers
docker-compose.yml
render.yaml
vercel.json
```

## Privacy and Safety Design

- The default local setup runs Ollama locally. A configured Groq deployment is hosted inference
  and sends relevant conversation context to that service.
- PostgreSQL stores application sessions, messages, structured intake, matches, and simulated
  referrals. Keep local demo data synthetic and protect any `.env` file.
- The backend includes log-redaction helpers and enables redaction by default; this is not a
  substitute for reviewing logs, access controls, or deployment configuration.
- Browser speech recognition is provided by the browser's Web Speech API implementation. Its
  availability and processing behavior depend on the browser; do not assume microphone audio is
  processed entirely on-device.
- The demo's consent workflow and safety wording do not establish legal, privacy, or regulatory
  compliance.
- No production readiness, clinical validation, provider verification, or independent security
  audit is claimed.

## Team

| Name | Role |
|---|---|
| Dipak | System Architect |
| Bhushan | Backend Development |
| Aakanksha | Frontend Development |
| Prachi | AI/ML Engineer |

Third-year AI/ML project, R.C. Patel Institute of Technology, Shirpur.

## References and Attribution

Project implementation and deployment details are documented in [`docs/`](docs/). Upstream
provenance and the project's licensing status are recorded in [`ATTRIBUTION.md`](ATTRIBUTION.md).

## License

No standalone license is declared for this repository. See [ATTRIBUTION.md](ATTRIBUTION.md) for
the upstream license status and the permission required before public distribution.
