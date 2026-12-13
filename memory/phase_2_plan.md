# Phase 2 — Fix the Complete Care-Seeker Journey

## Current State Analysis

The care-seeker journey currently works as follows:
1. User lands on homepage
2. User starts care navigation → opens chat
3. User provides information through guided conversation
4. User selects care requirements (done via AI conversation reaching MATCH_PROVIDERS state)
5. **Process STOPS** — After provider selection, the process doesn't complete

## Exact Issue Locations

### 1. `frontend/src/App.tsx` — `handleSelectProvider` (line 420-435)
```typescript
async function handleSelectProvider(providerId: string) {
    if (!sessionId) return;
    setLoading(true);
    setError(null);
    try {
      await selectProvider(sessionId, providerId);
      setSelectedProviderId(providerId);
      await refreshSession(sessionId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to select provider");
    } finally {
      setLoading(false);
    }
  }
```
This calls the backend `select_provider` endpoint but doesn't handle the referral consent flow.

### 2. `backend/app/services/conversation.py` — `select_provider` (line 535-576)
This function:
- Validates the provider is among session's matches
- Validates provider is active and eligible
- Creates/updates a ReferralRecordORM with status "awaiting_confirmation"
- **But does NOT advance the session state** beyond this point

### 3. `frontend/src/App.tsx` — `handleConfirmReferral` (line 473-505)
This is the critical missing link:
- Checks `requireFamilyAuth && !auth.authenticated` — shows sign-in prompt if Auth0 not configured
- Checks `requirePhoneVerification && !contactVerified` — shows verification prompt
- Calls `confirm_referral()` which in production mode sets status to "pending_operator_review"
- **But in demo mode**, sets status to "mock_complete" — the journey ends here

### 4. `backend/app/services/conversation.py` — `confirm_referral` (line 579-652)
In demo mode (line 628-629):
```python
if is_demo or not is_production:
    referral.status = "mock_complete"
    session.status = "completed"
```
This is where the journey stops — no further workflow.

### 5. Missing Workflow After Referral
The complete workflow that should follow:
1. Family selects provider → `select_provider()` creates referral with status "awaiting_confirmation"
2. Family confirms referral → `confirm_referral()` with share_consent=true
3. In production: referral status → "pending_operator_review" → staff sees it → admin reviews → assigns provider → sends referral
4. Provider sees referral in their inbox → accepts/declines
5. Status updates flow back to family

## What Needs to Be Implemented

### A. Complete the Care-Seeker Journey (non-demo mode)
1. After `select_provider()`, the session should advance and show consent UI
2. After `confirm_referral()`, the referral should go to "pending_operator_review"
3. Family should see "pending_operator_review" status with explanation
4. Family should be able to track request status

### B. Fix Provider Sign-In (Authentication)
1. Configure Auth0 with proper roles: "family", "provider", "admin"
2. Provider sign-in should land on provider dashboard
3. Provider should see only their assigned referrals

### C. Implement Provider Onboarding
1. Add navigation from homepage to provider onboarding
2. Provider registers with organization info
3. Application goes to admin for review
4. Upon approval, provider becomes active and visible

### D. Complete Admin/Reviewer Dashboard
1. View all authorized requests
2. Review and approve/reject
3. Assign approved provider
4. Send referral to provider
5. Track provider response

### E. Enhance Matching Explanations
1. Show detailed explanations for every recommended provider
2. Include: why selected, which requirements match, location compatibility, budget compatibility, availability, qualifications, limitations

### F. Configure Email Notifications
1. Set Resend API key
2. Set staff notification email
3. Enable email notifications in production

### G. Clean Up Florence References
1. Replace all "Florence" references with "Zenkai"
2. Update ATTRIBUTION.md to reflect current project status
3. Update docs and comments