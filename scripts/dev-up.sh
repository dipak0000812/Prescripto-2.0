#!/usr/bin/env bash
# Zenkai local full-stack bootstrap.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Zenkai dev-up"
echo ""

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: Docker is required. Install Docker Desktop and retry." >&2
  exit 1
fi

echo "==> Building and starting Postgres, Ollama, API, and frontend"
docker compose up -d --build

echo ""
docker compose ps
echo ""
echo "Frontend: http://127.0.0.1:5173"
echo "API health: http://127.0.0.1:8002/health"
echo "Ollama downloads llama3.2:3b on first startup; allow the initial pull to finish."
