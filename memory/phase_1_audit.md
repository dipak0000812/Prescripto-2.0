# Phase 1 — Repository Audit and Baseline

## Project Overview
Zenkai is an India-focused elder-care navigation platform, an adaptation of the "Florence" project. It collects care requirements through a guided conversation, matches families with providers, and supports a staff-reviewed referral workflow.

## Architecture Layers

### Frontend (React + TypeScript + Vite)
- `frontend/src/App.tsx` — Main app component with role-aware routing
- `frontend/src/api.ts` — API client
- `frontend/src/auth.tsx` / `authContext.ts` — Auth0 integration
- `frontend/src/LandingPage.tsx` — Homepage
- `frontend/src/PortalPages.tsx` — Provider/staff portals
- Conversation flow across 17 states via state machine

### Backend (FastAPI + Python 3.12 + SQLAlchemy)
- `backend/app/api/` — API routes (sessions, providers, referrals, admin)
- `backend/app/agent/` — Conversation state machine, care recommender
- `backend/app/matching/` — Provider scoring engine
- `backend/app/services/` — Conversation, extraction, notifications
- `backend/app/models/` — Pydantic models (intake, provider, match)
- `backend/app/db/` — SQLAlchemy ORM models and migrations
- `backend/app/security/` — Auth0 JWT validation

### Data
- `data/providers.json` — 27 fictional provider records
- `data/demo_script.json` — Synthetic Pune scenario

### Key Models
- **IntakeRecord** — Structured care requirements (caller, care recipient, needs, timing, location, financial, preferences, consent, safety)
- **ProviderRecord** — Provider info (type, address, pricing, supports, availability, languages, amenities, quality)
- **MatchResult** — Scored match with strengths and concerns
- **ReferralRecordORM** — Care request with status tracking

### Currently Working Functionality (verified with 219 passing tests)
1. Guided conversation state machine
2. Structured intake with required field checks
3. Rule-based provider matching with scoring
4. Demo mode: simulated referral completion
5. Provider application workflow (submit, review, approve/reject)
6. Basic notification enqueue system (email not configured)
7. Auth0 authentication scaffold (not configured)
8. Session management with access cookies

### Currently Broken / Missing Functionality
1. **Auth0 not configured** — `auth0_domain` and `auth0_audience` are empty in `.env`
2. **Provider sign-in broken** — No working Auth0 flow for providers
3. **Provider onboarding not visible** — No navigation from homepage
4. **Admin panel incomplete** — Staff portal exists but limited functionality
5. **Complete care-seeker journey stops** — After provider selection, process stalls
6. **Email notifications not functional** — Resend API key and staff email not configured
7. **Provider referral inbox not implemented** — Providers don't see assigned referrals
8. **Matching explanations limited** — Strengths/concerns shown but could be more detailed
9. **State transitions not fully validated** — Some edge cases in consent/referral flow
10. **Florence references throughout codebase** — Need cleanup for Zenkai branding

## Priority Fixes Needed
1. Configure Auth0 for family, provider, and admin roles
2. Fix provider sign-in/authentication flow
3. Complete care-seeker journey: selection → request → admin review → provider assignment → referral → provider acceptance/decline → family status update
4. Implement provider onboarding page
5. Complete admin/reviewer dashboard
6. Enhance matching explanations with detailed justifications
7. Fix email notification configuration
8. Clean up Florence/Zenkai references consistently