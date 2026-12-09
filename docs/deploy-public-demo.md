# Deploy Zenkai with Render, Vercel, Neon, and Groq

Production deployment separates the frontend (Vercel), API (Render), database (Neon), and
hosted language model (Groq). Patient intake extraction remains rule-based in this mode:
`ENABLE_OLLAMA=false` avoids sending intake data to a hosted extraction model.

## 1. Neon PostgreSQL

1. Create a Neon project and database.
2. Copy the Postgres connection string. Set it as Render's `DATABASE_URL` secret; the backend
   accepts standard `postgresql://` and `postgresql+asyncpg://` URLs and uses its synchronous
   `psycopg` driver internally.
3. Keep the connection string private.

The Render startup runs the checked-in Alembic migration and loads the provider seed on each
process start. Seed IDs are upserted, so restarts do not create duplicate providers.

## 2. Render API

1. Create a Render Blueprint from the repository root using [`render.yaml`](../render.yaml).
2. Set `DATABASE_URL` to the Neon connection string, `GROQ_API_KEY` to a Groq API key, and
   `CORS_ORIGINS` to the exact Vercel origin (for example `https://zenkai.example`).
3. Deploy and wait for `/health` to pass.

The blueprint sets `LLM_PROVIDER=groq`, `ENABLE_OLLAMA=false`, and `USE_ALEMBIC=true`. Keep the
provider API key server-side; do not add it to Vercel or frontend variables.

## 3. Vercel frontend

1. Import the repository into Vercel and leave the project root at the repository root.
   [`vercel.json`](../vercel.json) installs/builds from `frontend/` and publishes `frontend/dist`.
2. Set the build-time variable `VITE_API_BASE_URL` to the Render API origin, with no trailing
   slash (for example `https://zenkai-api.onrender.com`).
3. Deploy, then update Render's `CORS_ORIGINS` to the deployed Vercel origin and redeploy the API.

## 4. Local Docker stack

```bash
docker compose up -d
```

Compose starts PostgreSQL 16, Ollama and its `llama3.2:3b` model, the FastAPI backend, and the
production Vite/Nginx frontend. The backend waits for database health and the local model pull,
then migrates and seeds before its health check passes. Postgres data is stored in the
`postgres-data` named volume; Ollama model files use `ollama-data`. `docker compose down` preserves
both. Avoid `docker compose down -v` if the persisted database is needed.
