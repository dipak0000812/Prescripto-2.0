# Architecture

## Design principles

1. **Structured over free-form** — the state machine owns transitions; the LLM assists with phrasing and extraction on web.
2. **Deployment-aware privacy** — local development uses Ollama; the evaluation deployment can
   send prompt context to hosted Groq. Public demos must use synthetic details.
3. **Explainable matching** — deterministic scoring with human-readable strengths/concerns.
4. **One conversation engine** — web and phone share `services/conversation.py`; only transport differs.

## System context

```mermaid
flowchart TB
    subgraph web [Web — M1]
        Browser[React UI]
        WebSpeech[Web Speech API]
        Browser --> WebSpeech
    end

    subgraph phone [Phone — M2]
        Twilio[Twilio voice]
        Pipecat[Pipecat pipeline]
        Whisper[Whisper STT]
        Piper[Piper TTS]
        Twilio --> Pipecat
        Pipecat --> Whisper
        Pipecat --> Piper
    end

    subgraph backend [Backend — FastAPI]
        SessionAPI[Session API]
        TwilioAPI[Twilio API]
        Conv[Conversation service]
        SM[State machine]
        Extract[Intake extraction]
        Ollama[Local Ollama]
        Groq[Optional hosted Groq]
        Rec[Care recommender]
        Match[Matching engine]
        Safety[Safety detection]

        SessionAPI --> Conv
        TwilioAPI --> Conv
        Conv --> SM
        Conv --> Extract
        Extract --> Ollama
        Extract --> Safety
        Conv --> Rec
        Conv --> Match
    end

    subgraph data [Data layer]
        PG[(Postgres)]
        Seed[data/providers.json]
    end

    Browser -->|REST + SSE| SessionAPI
    Pipecat -->|transcripts| Conv
    Conv --> Ollama
    Conv -. evaluation configuration .-> Groq
    SessionAPI --> PG
    TwilioAPI --> PG
    Match --> Seed
    Match --> PG
```

## Web vs phone behavior

| Aspect | Web | Phone |
|--------|-----|-------|
| Transport | REST JSON + SSE stream | Twilio webhooks + WebSocket media |
| Replies | Ollama (with scripted fallback) | Scripted stage prompts by default |
| Extraction | Ollama JSON + rules | Rules only (lower latency) |
| Voice | Browser Web Speech API | Whisper STT + Piper TTS |
| Caller phone | Collected in contact stage | Pre-filled from Twilio `From` when available |

Phone defaults to scripted replies (`TELEPHONY_SCRIPTED_REPLIES=true`) because live Ollama calls added ~8s latency and echo-driven repeats. The same state machine and intake schema apply to both channels.

See [conversation-engine.md](conversation-engine.md) and [telephony.md](telephony.md).

## Repository layout

```text
zenkai/
├── backend/                 # FastAPI application
│   ├── app/
│   │   ├── agent/           # State machine, care recommender, prompts, safety
│   │   ├── api/             # REST routes (sessions, operator, twilio, demo)
│   │   ├── db/              # SQLAlchemy models, engine, Alembic helper
│   │   ├── matching/        # Provider scoring engine
│   │   ├── models/          # Pydantic domain models
│   │   ├── security/        # Log redaction
│   │   ├── services/        # Conversation, Ollama, extraction, Twilio
│   │   └── voice/           # Pipecat pipeline, Zenkai processor
│   └── tests/               # pytest suite
├── frontend/                # React + Vite + TypeScript
├── data/
│   └── providers.json       # 27 fictional Indian provider records
├── docs/                    # This documentation set
├── scripts/                 # test, lint, pre-push gate, telephony-dev
└── docker-compose.yml       # PostgreSQL, Ollama, API, and frontend
```

## Request flow — web message

```mermaid
sequenceDiagram
    participant UI as React UI
    participant API as FastAPI
    participant Conv as Conversation
    participant Ext as Extraction
    participant Ollama as Ollama
    participant SM as State machine
    participant DB as Postgres

    UI->>API: POST /sessions/{id}/messages
    API->>Conv: process_user_message
    Conv->>DB: persist user message
    Conv->>Ext: extract fields
    alt ENABLE_OLLAMA and Ollama available
        Ext->>Ollama: JSON extraction prompt
        Ollama-->>Ext: intake patch
    else fallback
        Ext->>Ext: rule-based extraction
    end
    Conv->>SM: advance_state
    Conv->>Ollama: generate reply (streamed SSE)
    Conv->>DB: persist intake + assistant message
    API-->>UI: reply, state, intake, matches
```

## Request flow — phone call

```mermaid
sequenceDiagram
    participant Caller as Caller
    participant Twilio as Twilio
    participant API as FastAPI
    participant Pipe as Pipecat
    participant Conv as Conversation
    participant DB as Postgres

    Caller->>Twilio: inbound call
    Twilio->>API: POST /twilio/voice
    API->>DB: create session + call record
    API-->>Twilio: TwiML Connect Stream
    Twilio->>Pipe: WS /twilio/media
    Pipe->>Conv: greeting (scripted)
    loop each turn
        Caller->>Pipe: audio
        Pipe->>Conv: transcript (rules extraction)
        Conv->>DB: intake + messages
        Conv-->>Pipe: scripted reply
        Pipe->>Caller: Piper TTS
    end
```

## Persistence

| Table | Purpose |
|-------|---------|
| `sessions` | Conversation session, current state |
| `messages` | Turn-by-turn transcript |
| `intakes` | Structured JSON + completion % |
| `providers` | Seeded from `data/providers.json` |
| `care_recommendations` | Primary care type + rationale |
| `matches` | Top 1–3 provider results |
| `referrals` | Selected provider + mock status |
| `call_records` | Twilio call SID, status, linked session |

Tables are created on startup via `init_db()` (SQLAlchemy `create_all`). Set `USE_ALEMBIC=true` to apply versioned migrations instead.

## LLM responsibilities vs application responsibilities

| Concern | Owner |
|---------|-------|
| Which stage comes next | **State machine** |
| Required fields for qualification | **IntakeRecord.missing_required_fields()** |
| Natural language reply (web) | **Ollama** (fallback: scripted prompts) |
| Natural language reply (phone) | **Scripted STATE_PROMPTS** (default) |
| Field extraction (web) | **Ollama JSON** + **rule-based fallback** |
| Field extraction (phone) | **Rules only** |
| Provider ranking | **Matching engine** (deterministic) |
| Emergency escalation | **Safety phrase detector** |

## Real-time updates & scaling

Zenkai delivers live status and notification updates using Server-Sent Events (SSE) with automatic client reconnection and polling fallback:

- **SSE streams**:
  - `GET /events` requires an authenticated session, scopes events by role (`admin`/`staff`) and `user_id` (`patient` / approved `provider`), and sends `: heartbeat` every `20s`.
  - `GET /notifications/stream` pushes newly committed rows in `in_app_notifications` (`event: notification`) to each authenticated recipient across `patient`, `provider`/`provider_applicant`, and `admin`/`staff` roles.
- **Polling fallback & unread bell**: Frontend dashboards reconnect on disconnect and fall back to periodic HTTP polling (`10–15s` / dashboard `useLiveEvents`), while `/notifications`, `PATCH /notifications/{id}/read`, and `PATCH /notifications/read-all` drive the notification bell unread counts for all three roles.
- **Transactional emails**: When `ENABLE_EMAIL_NOTIFICATIONS=true` and `RESEND_API_KEY` / `EMAIL_FROM_ADDRESS` / `STAFF_NOTIFICATION_EMAIL` are configured, lifecycle events enqueue email messages in `notification_outbox` for delivery by `_notification_worker`.
- **Single-process pub/sub vs multi-instance deployments**: The current `EventBroker` in [backend/app/services/events.py](../backend/app/services/events.py) uses an in-process pub/sub registry (`WEB_CONCURRENCY=1`). Running multiple backend instances or multiple worker processes requires replacing the in-process broker with a shared **Redis Pub/Sub** channel so SSE subscribers connected to one instance receive events published on another.

## Related docs

- [Conversation engine](conversation-engine.md)
- [Telephony setup](telephony.md)
- [API reference](api.md)
- [Roadmap](roadmap.md)
