# Twilio telephony setup

Zenkai M2 lets callers dial a Twilio number and talk to the same intake engine as the web app. Audio stays local: Whisper for speech-to-text, Piper for text-to-speech. Replies use **scripted stage prompts** by default (Ollama is still used on the web UI).

## Prerequisites

- Twilio account with a voice-capable phone number
- [ngrok](https://ngrok.com/) or Cloudflare Tunnel (Twilio needs a public HTTPS/WSS URL)
- Docker Desktop and a running Zenkai Compose stack
- A root `.env` containing the Twilio credentials and public URLs below

The ordinary Docker image does not include telephony dependencies. Use the telephony Compose
override, which builds the backend with the optional telephony extra and passes the root `.env`
into that service. The default web stack remains unchanged when this override is not used.

## Configure `.env`

```dotenv
ENABLE_TELEPHONY=true
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_PHONE_NUMBER=+E164_NUMBER_FROM_TWILIO
PUBLIC_BASE_URL=https://YOUR-TUNNEL.ngrok-free.app
PUBLIC_WEBSOCKET_URL=wss://YOUR-TUNNEL.ngrok-free.app/twilio/media
PUBLIC_DEMO_MODE=false
```

`TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` come from Twilio Console → Account Info. Buy or
activate a real Voice-capable number under Phone Numbers → Manage → Buy a number, then copy it
from Active Numbers in E.164 format. Number availability and regulatory requirements vary by
country; see [Twilio's India voice guidelines](https://www.twilio.com/en-us/guidelines/in/voice).
The sample Zenkai contact number is not a Twilio number.

`PUBLIC_BASE_URL` and `PUBLIC_WEBSOCKET_URL` come from your tunnel's public HTTPS forwarding
hostname. `PUBLIC_BASE_URL` must match the public host Twilio calls, without a trailing slash.
Use `wss://` for the WebSocket URL. The account SID, Auth Token, and webhook URLs must not be
committed or pasted into public issues.

## Start the stack and expose the API

From the repository root, build and start the optional telephony-enabled backend:

```bash
docker compose -f docker-compose.yml -f docker-compose.telephony.yml up -d --build
```

The override requires `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `PUBLIC_BASE_URL`, and
`PUBLIC_WEBSOCKET_URL` to be set in `.env`. The base Compose configuration and its default backend
image are not changed by using the regular `docker compose up -d` command.

The Compose API is mapped to host port 8002 by default. In another terminal, start ngrok:

```bash
ngrok http 8002
```

Leave ngrok running. If the assigned hostname changes, update both public URL values and both
Twilio webhooks, then recreate the backend with the telephony Compose command above.

## Configure the Twilio number

On your Twilio phone number:

| Setting | Value |
|---------|-------|
| **A call comes in** | Webhook `POST` → `https://YOUR-TUNNEL.ngrok-free.app/twilio/voice` |
| **Call status changes** | Webhook `POST` → `https://YOUR-TUNNEL.ngrok-free.app/twilio/status` |

`PUBLIC_BASE_URL` is used for Twilio signature validation. Validation fails closed if the Auth
Token or Twilio request-validation dependency is missing.

## What happens on a call

1. Twilio hits `POST /twilio/voice` → Zenkai creates a session + call record and returns `<Connect><Stream>` TwiML.
2. Twilio opens `WSS /twilio/media` → Pipecat pipeline starts.
3. Zenkai speaks the greeting (Piper TTS).
4. Caller speech → Whisper STT → `process_user_message()` → Piper speaks the reply.
5. Transcript and intake land in Postgres; operator view works the same as web sessions.
6. On hang-up, the call record is marked completed.

### Phone-specific behavior

| Behavior | Detail |
|----------|--------|
| Scripted replies | `TELEPHONY_SCRIPTED_REPLIES=true` (default) — faster, predictable for demos |
| Rules-only extraction | No Ollama on live calls — avoids ~8s latency |
| Caller ID | Twilio `From` pre-fills `intake.caller.phone` |
| Contact stage | `COLLECT_CALLER_CONTACT` asks for phone for referral coordination (not callback framing) |
| Echo filter | Short filler and repeated assistant phrases dropped from transcripts |

Set `TELEPHONY_SCRIPTED_REPLIES=false` to experiment with Ollama on phone (slower, less predictable).

## Troubleshooting

| Symptom | Check |
|---------|-------|
| 503 on `/twilio/voice` | `ENABLE_TELEPHONY=true` and `PUBLIC_WEBSOCKET_URL` set |
| WebSocket closes immediately | `pip install -e '.[telephony]'` in backend venv |
| Invalid Twilio signature | `PUBLIC_BASE_URL` matches ngrok URL exactly |
| Slow first response | First Whisper/Piper model download; use smaller models in `.env` |
| No Ollama replies | `ENABLE_OLLAMA=true` and Ollama reachable; fallbacks still work |

## Architecture

Phone calls reuse `backend/app/services/conversation.py` — the Pipecat layer only handles audio transport. See [architecture.md](architecture.md).
