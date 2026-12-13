# Phase 3 — Provider Connection and Email Workflow

## Current State

The provider connection workflow has these issues:

1. **select_provider() creates referral with status "awaiting_confirmation"** 
2. **confirm_referral() in demo mode sets status to "mock_complete"** — journey ends
3. **In production mode**, confirm_referral sets status to "pending_operator_review"
4. **No email notifications are actually sent** — Resend API key and staff email are empty
5. **Provider inbox not implemented** — providers don't see assigned referrals
6. **No status tracking for family after submission**

## Required Workflow

```
Family selects provider
    ↓
Referral created with status "awaiting_confirmation"
    ↓
Family provides consent (share_consent=true, contact verified)
    ↓
confirm_referral() sets status based on mode:
  - Demo: "mock_complete" (currently stops here - NEEDS FIX)
  - Production: "pending_operator_review"
    ↓
Staff/Admin dashboard receives new referral
    ↓
Admin reviews and assigns provider
    ↓
Admin sends referral to provider
    ↓
Provider sees referral in inbox
    ↓
Provider accepts or declines
    ↓
Status updates flow back to family
```

## Implementation Plan

### A. Fix confirm_referral to properly handle both demo and production modes

Current issue: In demo mode, the status goes to "mock_complete" and the journey stops.

Fix: In demo mode, we should still advance the state and allow the family to see the result, but mark it as simulated. In production mode, the referral goes to "pending_operator_review" for staff to handle.

### B. Enqueue notification when referral is submitted

The `notify_staff_of_referral()` function already exists in `notifications.py` but needs to be called properly.

### C. Implement provider inbox dashboard

Provider should see referrals assigned to them after admin sends the referral.

### D. Implement provider accept/decline workflow

Provider should be able to accept or decline a referral, and the status should update accordingly.

### E. Track status back to family

Family should see the updated status after provider response.

## Files to Modify

1. `backend/app/services/conversation.py` — Fix `confirm_referral()` and add notification enqueue
2. `backend/app/api/sessions.py` — Handle referral status updates properly
3. `frontend/src/App.tsx` — Update referral consent flow and status display
4. `backend/app/services/notifications.py` — Ensure notify_staff_of_referral works
5. New: Provider dashboard component
6. New: Admin provider assignment endpoint