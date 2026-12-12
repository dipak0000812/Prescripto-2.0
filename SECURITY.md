# Security Policy — Zenkai

## Demo disclaimer

Zenkai is a student prototype for elder-care navigation. It is not production-ready or a medical service. Demo scenarios and provider listings use synthetic data only.

## What we do not store in git

- Environment files with real credentials (`.env`)
- API keys, tokens, or private keys
- Real personal or health information (names, phones, emails, medical details)
- Conversation transcripts or intake records from live sessions

Runtime data is stored in the configured database. Keep database access private and follow the
configured retention policy.

## Inference and external processors

The default local setup processes conversations with **Ollama running locally**. Deployment
configurations may differ: the evaluation settings in `render.yaml` use the hosted Groq API, so
prompt context is sent to Groq. Use synthetic data in the public demo and do not claim that all
deployments keep prompts on local infrastructure. Keep model-provider credentials in the
server-side secret manager, never in frontend variables.

Production phone verification sends a mobile number and verification transaction to Twilio Verify.
Transactional emails are sent through Resend when enabled. Review the relevant privacy notices and
provider terms before enabling these integrations.

## Developer setup

1. Copy `.env.example` to `.env` and fill in local values.
2. Never commit `.env`.
3. Install pre-commit hooks before your first commit:

   ```bash
   brew install gitleaks pre-commit ruff
   pre-commit install
   pre-commit install --hook-type pre-push
   pre-commit run --all-files
   ```

## Reporting a vulnerability

If you discover a security issue, please **open a [GitHub Security Advisory](https://github.com/security-advisories)** on this repository rather than filing a public issue with sensitive details.

Do not include real user data, credentials, or exploit details in public issues.
