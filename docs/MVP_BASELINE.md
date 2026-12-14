# MVP Request Flow Baseline

- **Branch:** `mvp-request-flow` (created from `085327a`)
- **Date:** 2026-12-14
- **Git status before Phase 0 changes:** Clean tracked working tree (`backend/checklists/` pre-existing untracked)

## Baseline Verification Counts

| Check | Command | Result | Details |
|---|---|---|---|
| Backend pytest | `cd backend && pytest -q` (`DATABASE_URL=sqlite+pysqlite:///:memory:`) | **PASS** | `264 passed` (`18.41s`) |
| Frontend tests | `cd frontend && npm test -- --run` | **PASS** | `20 passed, 0 failed` (`704.81ms`) |
| Frontend lint | `cd frontend && npm run lint` (`oxlint`) | **PASS** | `0 warnings, 0 errors` |
| Frontend build | `cd frontend && npm run build` (`tsc -b && vite build`) | **PASS** | Built cleanly (`511ms`) |

All subsequent phases must keep all 264+ backend tests, 20+ frontend tests, linter checks, and TypeScript/Vite production builds green.
