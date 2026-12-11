# API Reference

Base URL (Docker Compose): `http://127.0.0.1:8002`

Interactive docs: `http://127.0.0.1:8002/docs` (FastAPI Swagger UI)

For source development, run the backend on port `8001` and point the Vite frontend at that port.

## Health

### `GET /health`

```json
{ "status": "ok", "service": "zenkai" }
```

## Sessions

### `POST /sessions`

Start a new conversation. Seeds providers into Postgres if empty. Returns initial greeting.

**Response**

```json
{
  "session_id": "uuid",
  "state": "GREETING",
  "greeting": "Thank you for reaching out. I'm Zenkai..."
}
```

### `GET /sessions/{session_id}`

Full session snapshot for UI refresh.

**Response fields**

| Field | Type | Description |
|-------|------|-------------|
| `session_id` | string | UUID |
| `state` | string | Current conversation state |
| `status` | string | `active` or `completed` |
| `intake` | object | Full structured intake JSON |
| `completion_percent` | int | 0–100 required-field completion |
| `missing_fields` | array | Required intake field keys still empty |
| `messages` | array | `{ role, content, created_at }` |
| `matches` | array | Provider match explanations |
| `care_recommendation` | object? | Primary care type + rationale |
| `referral` | object? | `{ provider_id, status }` if selected |

### `POST /sessions/{session_id}/messages`

Send a user message; receive assistant reply and updated intake.

**Request**

```json
{ "content": "Yes, you may store my information." }
```

**Response**

```json
{
  "content": "Assistant reply text",
  "state": "UNDERSTAND_REASON_FOR_CALL",
  "intake": { "...": "..." },
  "matches": null,
  "care_recommendation": null
}
```

When intake is complete and state reaches matching, `matches` and `care_recommendation` may be populated.

### `POST /sessions/{session_id}/messages/stream`

Same request body as `/messages`, but streams the assistant reply via **Server-Sent Events** (`text/event-stream`).

**Events**

| Event | Payload | Description |
|-------|---------|-------------|
| `token` | `{ "text": "..." }` | Incremental reply chunk |
| `done` | Same shape as `/messages` response | Final turn metadata after reply is saved |
| `error` | `{ "detail": "..." }` | Stream failed |

The frontend uses this endpoint by default for progressive reply rendering.

### `POST /sessions/{session_id}/select-provider`

Record user's provider choice (status `pending`).

**Request**

```json
{ "provider_id": "provider_001" }
```

### `POST /sessions/{session_id}/confirm-referral`

Validate consent and submit a provider-specific referral. In public demo mode
the result is simulated; in real production it enters `pending_operator_review`
for staff-assisted coordination. Requires a provider selection, contact/store
consent, and explicit sharing consent. Production also requires phone
verification.

**Response**

```json
{
  "session_id": "uuid",
  "provider_id": "provider_001",
  "status": "pending_operator_review"
}
```

### `POST /sessions/{session_id}/saved-profile`

Save a reusable care profile only after session phone verification and an
explicit `save_for_future` choice. The profile is encrypted and expires after
90 days; this does not save the transcript or prior sharing/consent choices.

```json
{ "save_for_future": true }
```

### `POST /family-profiles/resume/start`

Request an SMS code for a saved profile. The response is intentionally generic
to avoid revealing whether a phone number has a profile.

```json
{ "phone": "+919876543210" }
```

### `POST /family-profiles/resume/verify`

Verify the code and return profile summaries plus a short-lived, single-use
resume token. The token must be used within five minutes.

### `POST /family-profiles/resume`

Exchange `profile_id` and `resume_token` for a fresh session. The response
includes the new session cookie; previous transcripts and consent choices are
not restored.

### `POST /family-profiles/delete`

Delete the saved profile using the same single-use token returned after phone
verification.

### `GET /admin/access`

Return the authenticated caller's own Auth0 permission claims. The staff UI
uses these claims to show provider-review and referral-coordination sections
independently; API routes still enforce permissions server-side.

## Errors

| Code | Meaning |
|------|---------|
| 404 | Session not found |
| 400 | Referral validation failed (missing consent or provider) |

## CORS

Configured via `CORS_ORIGINS` in `.env`. Default includes both `localhost` and `127.0.0.1` on port 5173.

## Operator

### `GET /operator/sessions/{session_id}`

Internal operator view: lead score, transcript, match referral economics, and referral status.

| Field | Description |
|-------|-------------|
| `lead_score` | 0–100 lead quality score |
| `lead_category` | `highly_qualified`, `qualified`, `needs_follow_up`, or `incomplete_or_exploratory` |
| `lead_breakdown` | Points by signal (identity, care needs, budget, etc.) |
| `transcript` | Full message history |
| `matches[].estimated_referral_value` | Internal referral bounty (operator-only) |
| `referral.estimated_referral_value` | Bounty for selected provider, if any |

## Demo

### `GET /demo/script`

Returns the seeded Kothrud post-stroke walkthrough (`data/demo_script.json`) for UI replay.

Terminal walkthrough (no server required):

```bash
./scripts/run-demo.sh
```

## Telephony (Twilio)

Requires `ENABLE_TELEPHONY=true`, tunnel URLs in `.env`, and `pip install -e '.[telephony]'` in `backend/`.

### `POST /twilio/voice`

Twilio voice webhook. Creates a session + call record, returns TwiML that opens a bidirectional media stream.

### `POST /twilio/status`

Call status callback. Updates the linked call record when Twilio reports `completed`, `failed`, etc.

### `WS /twilio/media`

Twilio Media Streams WebSocket. Runs the Pipecat pipeline (local Whisper STT + Piper TTS) and routes transcripts through the same conversation engine as the web UI.

Setup: [telephony.md](telephony.md)

## Not yet implemented

- Outbound dial-out campaigns
- Production-grade call recording

See [roadmap.md](roadmap.md).
