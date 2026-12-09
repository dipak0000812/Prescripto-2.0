# Zenkai — elder-care navigation for Indian families

Zenkai guides Indian families through a structured, compassionate intake (by web chat or browser
voice), recommends care options, matches sample providers, and records a **simulated** referral.
Project provenance and licensing information is documented in [ATTRIBUTION.md](ATTRIBUTION.md).

All providers in this repo are **fictional sample data**. Zenkai is a student project and is not
medical advice or an emergency service — in an emergency call **112** (ambulance **108**).

## Run locally

Requires Docker Desktop. The stack includes PostgreSQL 16, Ollama (`llama3.2:3b`), the API,
and the production-built frontend. On first startup, Ollama downloads its model; later starts
reuse the named model and database volumes.

```bash
docker compose up -d
```

Open <http://127.0.0.1:5173> and click **Watch Guided Demo**. The API waits for PostgreSQL,
runs Alembic migrations, and idempotently seeds all 27 fictional Indian providers before becoming
healthy. PostgreSQL and Ollama data persist in named Docker volumes; `docker compose down` keeps
them, while `docker compose down -v` deletes them.

The local Compose API health endpoint is <http://127.0.0.1:8002/health>.

To use Groq instead of the local model, set `LLM_PROVIDER=groq`, `GROQ_API_KEY`, and
`ENABLE_OLLAMA=false` in `.env` before starting the stack. For cloud deployment, use
Render + Vercel + Neon + Groq; see [deployment guide](docs/deploy-public-demo.md).

## Tests

```bash
cd backend && DATABASE_URL=sqlite+pysqlite:///:memory: pytest -q --ignore=tests/test_telephony_pipeline.py
cd frontend && npm run lint && npm run build
```

`test_telephony_pipeline.py` needs the optional telephony extra (`pip install -e ".[telephony]"`).

## Deploy the public demo

Render (FastAPI) + Vercel (frontend) + Neon (Postgres) + Groq (LLM) —
see [docs/deploy-public-demo.md](docs/deploy-public-demo.md).

## Docs

[Quick start](docs/quick-start.md) · [Architecture](docs/architecture.md) · [API](docs/api.md) ·
[Conversation engine](docs/conversation-engine.md) · [Matching](docs/matching-and-referrals.md) ·
[Security](SECURITY.md) · [Roadmap](docs/roadmap.md)
