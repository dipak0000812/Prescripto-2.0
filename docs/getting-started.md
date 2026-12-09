# Getting Started

For the fastest setup, see [quick-start.md](quick-start.md). This guide includes local development
and contributor setup.

## Requirements

- Docker Desktop with Docker Compose
- Python 3.12+ and Node.js 22+ for source development
- Git, pre-commit, and gitleaks for contributing

## 1. Configure

```bash
cp .env.example .env
```

The full Compose stack also works with its built-in local defaults if you skip this step. Do not
commit `.env` or put cloud provider secrets in frontend environment variables.

## 2. Start the stack

```bash
docker compose up -d
docker compose ps
```

The first run downloads the Ollama image and `llama3.2:3b`. Once dependencies are healthy, the
backend applies Alembic migrations and upserts the Indian provider seed before reporting healthy.
Open <http://127.0.0.1:5173>; API health is at <http://127.0.0.1:8002/health>.

The Postgres data directory is a named Docker volume. Use `docker compose down` to stop without
removing data; avoid `docker compose down -v` unless you intend to delete that volume.

## 3. Develop from source (optional)

Leave `postgres`, `ollama`, and `ollama-model` running, then stop the packaged API and frontend:

```bash
docker compose up -d postgres ollama ollama-model
docker compose stop backend frontend
```

Run the API from `backend/`:

```bash
python -m venv .venv
# Activate .venv using the command for your shell.
pip install -e ".[dev]"
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

In another terminal, run the frontend:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Use <http://127.0.0.1:5173> for the dev UI. The host URLs in `.env.example` point to the mapped
Postgres and Ollama ports.

## 4. Contribute

```bash
pre-commit install
pre-commit install --hook-type pre-push
```

Run backend tests and frontend checks as described in [quick-start.md](quick-start.md).

## 5. Deploy

See [deploy-public-demo.md](deploy-public-demo.md) for Render + Vercel + Neon + Groq setup.
