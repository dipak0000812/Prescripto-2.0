# Deployment guide

Zenkai has two distinct deployment modes. **The Render blueprint is for a
teacher/judge evaluation demo only. It uses fictional provider examples and a
hosted Groq model. Do not enter real family or patient information there.**
The real-family pilot must use the private Ollama deployment described below,
with real providers verified by staff.

## Render evaluation demo

The [render.yaml](../render.yaml) deploys the frontend and API from one Docker
service and one origin. This keeps the browser's session cookie same-site. It
uses `PUBLIC_DEMO_MODE=true`, seeds the fictional catalogue as `demo` (never
`verified`), disables phone verification, and records simulated referrals.
The UI warns users not to enter real personal or medical information. Groq
processes demo conversation text; the configured data must remain synthetic.

1. Create a **separate Neon database/branch** for evaluation. Do not point the
   demo service at a database containing real family information.
2. Create a Render web service from this repository using the checked-in
   blueprint. After Render assigns its `onrender.com` URL, configure the
   deployment variables below in Render's environment settings.
3. Configure Auth0 as described in [auth-and-access.md](auth-and-access.md).
   Set the SPA callback URL, logout URL, and web origin to the exact Render
   HTTPS origin. Enable API RBAC/permission claims. A staff account must have
   both `manage:providers` and `manage:referrals` to run the full demo; the
   provider applicant needs `submit:provider_application`.
   In public demo mode, family intake and confirmation remain guest-accessible
   and simulated; they do not create an account-owned care request. Outside
   production demo mode, family confirmation remains simulated locally.
   Production non-demo family accounts need `create:care_requests` to submit
   and `read:own_care_requests` / `withdraw:own_care_requests` for the request
   API.
4. Set the following Render variables. `DATABASE_URL` is the Neon connection
   string; keep it secret and use its SSL-enabled URL.

   - `DATABASE_URL`
   - `GROQ_API_KEY`
   - `AUTH0_DOMAIN` and `AUTH0_AUDIENCE`
   - `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, and `VITE_AUTH0_AUDIENCE`

   The frontend Auth0 values are public client configuration, not secrets. Do
   not put the Groq key or any Auth0 client secret in frontend variables.
5. Wait for `/health` to pass, then run the sample walkthrough. Sign in with
   the provider applicant account to submit an application, sign in with a
   separate staff account to approve it, then use a family session to match
   and record a simulated referral. Use only synthetic test details.

The Render free web service can sleep when idle and cold-start, so allow startup
time before presenting. The Neon database persists separately from the service
container. Verify the chosen database plan's connection limits, backups, and
restore options before relying on it.

This deployment is **not** a real-family pilot: sample providers are fictional,
referrals are simulated, and conversation text is sent to Groq. The evaluation
configuration fails startup if Auth0, Groq, PostgreSQL, or migrations are not
configured. Twilio Verify is not used in demo mode.

## Real-family pilot requirements

Do not switch the evaluation deployment to real intake by changing one flag.
The production configuration deliberately requires private Ollama inference,
Twilio Verify, Auth0, and a reviewed PostgreSQL setup. The bundled 27-provider
catalogue is fictional and must not be used as a real directory. Before
accepting real families:

- Deploy the private Docker stack on a Linux VPS with enough memory, CPU, and
  disk for PostgreSQL and `llama3.2:3b`. Use
  [docker-compose.production.yml](../docker-compose.production.yml) and the
  host/domain instructions below.
- Obtain real provider participation and manually verify each listing using
  reliable sources. The production database intentionally starts without
  matchable providers.
- Configure and test Auth0, Twilio Verify SMS delivery to intended Indian
  networks, Resend transactional email, the family-profile encryption key,
  and distinct reviewer/coordinator Auth0 roles. See
  [phone-verification.md](phone-verification.md) and
  [auth-and-access.md](auth-and-access.md).
- Complete privacy, provider, consent, emergency, retention, and staff
  operating procedures with appropriate reviewers. This repository does not
  establish legal or clinical compliance.
- Test migrations, referrals, data retention, encrypted backups, restore, and
  operational monitoring before real intake.

For private production, copy `.env.example` to an untracked `.env`, use a
unique strong URL-safe `POSTGRES_PASSWORD`, set `DOMAIN`, Auth0 settings,
Twilio Verify credentials, and optional real `VITE_CONTACT_PHONE`. Keep
`APP_ENV=production`, `LLM_PROVIDER=ollama`, `ENABLE_OLLAMA=true`,
`PUBLIC_DEMO_MODE=false`, and `SEED_DEMO_PROVIDERS=false`. Configure Auth0
callback/logout/web-origin URLs as `https://DOMAIN`. Also set
`FAMILY_PROFILE_ENCRYPTION_KEY` to a generated Fernet key and configure
`ENABLE_EMAIL_NOTIFICATIONS=true`, `RESEND_API_KEY`, `EMAIL_FROM_ADDRESS`,
and `STAFF_NOTIFICATION_EMAIL`. Verify the sender/domain with Resend before
launch; production startup fails if these required values are missing.

Generate a Fernet key locally (do not paste it into chat or source control):

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Start on the VPS from the project root:

```sh
docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --build
```

Caddy serves HTTPS on ports 80/443; do not expose PostgreSQL, Ollama, or backend
ports publicly. PostgreSQL and Ollama use named volumes; `docker compose down
-v` deletes data. A named volume is not a backup. The retention worker deletes
expired family sessions after the configured period unless an open referral
needs to be retained. Separately saved family profiles are encrypted and expire
after 90 days; back up the encryption key securely, because losing it makes
those profiles unreadable.

## Render staging & production configuration checklist

For a real staging or production Render service backed by PostgreSQL (instead of the `evaluation` demo mode), set the following environment variables in Render before building and deploying:

### Backend runtime variables

| Variable | Value / Purpose |
|---|---|
| `ZENKAI_DEPLOYMENT_MODE` | `staging` or `production` (never `local` or `evaluation` on live intake) |
| `APP_ENV` | `production` |
| `PUBLIC_DEMO_MODE` | `false` (ensures zero mock/simulated data and `/runtime-config.js` outputs `"publicDemo": false`) |
| `SEED_DEMO_PROVIDERS` | `false` |
| `USE_ALEMBIC` | `true` |
| `DATABASE_URL` | PostgreSQL SSL connection string (`postgresql+psycopg://...` or Neon/Render Postgres URL) |
| `JWT_SECRET` | High-entropy random signing secret (`>= 32` chars) |
| `CORS_ORIGINS` | Exact HTTPS origin(s), e.g. `https://zenkai-staging.onrender.com` |
| `FAMILY_PROFILE_ENCRYPTION_KEY` | Generated Fernet key for encrypted `patient_profiles` |
| `ENABLE_AVAILABILITY_CHECKS` | `true` (enforces provider `capacity` + overlap locking and waitlist checks) |
| `COMPLAINT_AFTER_HOURS` | `72` (default 3-day threshold before emergency complaints & overdue auto-flagging) |
| `ENABLE_EMAIL_NOTIFICATIONS` | `true` when sending transactional emails |
| `RESEND_API_KEY` | Resend API secret key (when email enabled) |
| `EMAIL_FROM_ADDRESS` | Verified sender address (when email enabled) |
| `STAFF_NOTIFICATION_EMAIL` | Coordinator inbox for new applications, requests, and escalations |
| `LLM_PROVIDER` / `ENABLE_OLLAMA` | Production requires `LLM_PROVIDER=ollama` & `ENABLE_OLLAMA=true` (or Groq/staging mode per `config.py`) |

### Frontend build-time (`VITE_*`) variables

`VITE_*` variables are baked into the Vite production bundle at Docker build time (`npm run build`). Whenever any `VITE_*` value changes on Render, use **Manual Deploy → Clear build cache & deploy**:

- `VITE_API_BASE_URL` (leave empty for same-origin Docker deploy behind FastAPI, or set API HTTPS URL)
- `VITE_PUBLIC_DEMO=false`
- `VITE_CONTACT_PHONE` and `VITE_SUPPORT_EMAIL`
- `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, `VITE_AUTH0_AUDIENCE` (only if Auth0 is enabled alongside cookie/JWT auth)

### Database migrations & admin setup

Run migrations on deploy or in Render shell before accepting traffic:

```bash
cd backend && alembic upgrade head
python -m app.cli create-admin --email admin@example.org --name "Zenkai Admin"
```

Verify post-deploy:
- `GET /health` returns `{"status": "ok", "service": "zenkai"}`
- `GET /runtime-config.js` returns `"publicDemo": false`

## Local development

Copy `.env.example` to `.env` and run `docker compose up -d --build`. This
loopback-only development mode seeds fictional providers and uses a local auth
bypass. Never expose it publicly or enter real patient information.
