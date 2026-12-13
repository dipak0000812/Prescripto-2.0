# Auth0 security test results

## Summary

The local fail-closed and family-ownership regression checks passed. These
results are from local automated tests with synthetic identities and data;
they are not live Auth0 tenant or deployed-service verification.

## Executed checks

| Check | Result |
|---|---|
| Backend suite, excluding optional telephony test module | 218 passed |
| Unfiltered backend test collection | Blocked: `test_telephony_pipeline.py` imports optional `loguru`, which is not installed in this environment |
| Frontend tests | 8 passed |
| Frontend lint (`npm run lint`) | Passed |
| Frontend TypeScript/production build (`npm run build`) | Passed; Vite reports the existing main chunk is slightly over 500 kB |
| Ruff on changed Python implementation, tests, and migration | Passed |
| Alembic migration test on a fresh SQLite database | Passed; `c2f7a10d4b8e` is the new head and includes the nullable ownership column |
| Alembic offline SQL generation | Passed |
| `git diff --check` | Passed |

The Python test run emits a third-party Starlette/httpx deprecation warning;
the warning does not fail tests.

## Authorization scenarios covered

- Missing bearer credentials are rejected with 401 in development, test, and
  production; a bearer token cannot be accepted while Auth0 configuration is
  missing (503).
- Existing JWT tests verify RS256, issuer, audience, subject, and permissions
  handling. A valid principal missing a required permission receives 403.
- Guest sessions can still start and use intake. A guest cookie does not grant
  staff, family-account, or provider permissions.
- Family request listing, detail, and withdrawal are scoped to the current
  Auth0 `sub`. Another family cannot see or withdraw the record; an unowned
  legacy guest request is not automatically claimed.
- Family withdrawal is recorded in the existing event history before provider
  handoff; after provider handoff it is rejected with 409.
- A family principal cannot use reviewer/admin referral permissions.
- Provider applicants can read only their own applications; an applicant
  cannot access provider-review endpoints.
- Existing reviewer referral and provider-review tests use explicit synthetic
  reviewer principals instead of relying on an implicit development identity.
- Local development and public demo referral confirmation remain simulated
  and do not write an Auth0 owner. Production non-demo confirmation stores the
  authenticated family `sub` after explicit sharing consent.

## Not verified / remaining blockers

- No Auth0 tenant is configured in the local environment, and no authorized
  synthetic Auth0 accounts were supplied. Live login, tenant role assignments,
  permissions-claim behavior, callback/logout URLs, and real signed-token
  integration remain unverified. Follow
  [AUTH0_SETUP_GUIDE.md](./AUTH0_SETUP_GUIDE.md) with a tenant administrator.
- Provider referral inbox/response endpoints do not exist. Therefore
  cross-provider referral isolation and provider accept/decline behavior
  cannot yet be tested. The planned `read:provider_referrals` and
  `respond:provider_referrals` names are not active capabilities.
- Approved provider profiles are not yet linked to provider Auth0 identities.
- The family request endpoints are implemented, but there is no dedicated
  family request dashboard UI yet.
- Auth0 role/permission configuration, production environment values, and
  deployment were not changed. No commit or push was made.
