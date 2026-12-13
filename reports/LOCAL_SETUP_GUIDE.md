# Local Setup Guide

Use fictional data only. Do not enter real names, phone numbers, medical details, or provider
contact information into the evaluation app.

## Fastest path: Docker Compose

1. Install and start Docker Desktop.
2. From the repository root, run:

   ```powershell
   docker compose up -d
   ```

3. Wait for services to become healthy. Open:
   - Web app: `http://127.0.0.1:5173`
   - API health: `http://127.0.0.1:8002/health`
4. Choose **Watch Guided Demo** for the synthetic walkthrough.
5. Stop services without deleting volumes:

   ```powershell
   docker compose down
   ```

Avoid `docker compose down -v` unless you intentionally want to delete the local database and model
volumes. The full Docker startup was not run as part of this audit.

## Source development

The documented source workflow keeps PostgreSQL and Ollama in Docker and runs the API and frontend
from source. Follow [the project quick start](../docs/quick-start.md) for service-specific
configuration. Example PowerShell commands:

```powershell
# Backend terminal
Set-Location .\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload

# Frontend terminal
Set-Location .\frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Use `.env.example` as a reference. Never overwrite an existing `.env`, copy secrets into reports,
or put server credentials in frontend variables. Hosted-model settings send relevant prompts to
the configured provider; leave hosted integrations disabled for a local-only software test.

## Checks

```powershell
Set-Location .\backend
python -m pytest -q --ignore=tests/test_telephony_pipeline.py

Set-Location ..\frontend
npm test
npm run lint
npm run build
```

The telephony test module requires the optional telephony dependency set. This audit's backend
suite passed with that one module excluded; see [test results](TEST_RESULTS.md).
