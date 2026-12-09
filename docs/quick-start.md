# Quick Start

*India-focused elder-care navigation platform. See [ATTRIBUTION.md](../ATTRIBUTION.md) for project provenance and licensing information.*

## Run the full local stack

Requires Docker Desktop. No local Python, Node, or Ollama installation is needed for the packaged
stack.

```bash
docker compose up -d
```

Compose starts PostgreSQL 16, Ollama with `llama3.2:3b`, the FastAPI backend, and the production
Vite/Nginx frontend. On first run, allow the Ollama image and model to download. The API waits for
PostgreSQL and the model service, runs Alembic migrations, and idempotently seeds all 27 fictional
Indian providers before becoming healthy.

- Web app: <http://127.0.0.1:5173>
- API health: <http://127.0.0.1:8002/health>

Click **Watch Guided Demo** for the Kothrud, Pune post-stroke scenario, or start a conversation
manually. Select a matched provider to record a simulated referral.

PostgreSQL and Ollama use persistent named volumes. `docker compose down` stops the stack without
deleting data; `docker compose down -v` removes the database and model volumes.

For Groq in a local Compose run, set `LLM_PROVIDER=groq`, `GROQ_API_KEY`, and
`ENABLE_OLLAMA=false` in `.env` before starting. Production configuration is documented in
[deploy-public-demo.md](deploy-public-demo.md).

## Develop the frontend or backend

Start the full stack first with `docker compose up -d`. The API is available on port 8002 and the
frontend on 5173. For hot reload, stop only the packaged API/frontend with
`docker compose stop backend frontend`, then run them from source:

```bash
# Terminal 1
cd backend
python -m venv .venv
# Activate .venv using the command for your shell, then:
pip install -e ".[dev]"
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload

# Terminal 2
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

In source-development mode the database and Ollama remain in Docker. The root `.env.example`
defaults to host-mapped Postgres and Ollama URLs. Source-run backend and Vite use port 8001; Docker
maps its API to 8002 by default to avoid common host-port conflicts.

## Tests

```bash
cd backend
python -m pytest -q --ignore=tests/test_telephony_pipeline.py

cd ../frontend
npm run lint
npm run build
```

The excluded telephony test requires the optional `.[telephony]` dependencies.

## Optional telephony demo

See [telephony.md](telephony.md) for Twilio and tunnel setup. For local telephony development,
start only the infrastructure containers (`postgres`, `ollama`, and `ollama-model`) before
running the backend from source, so the Docker API does not occupy port 8001.
