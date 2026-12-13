# Bug Report and Open Items

## Fixed: long urgency response ignored

- **Severity:** Medium; intake usability
- **Cause:** A length guard in rule-based extraction rejected a complete natural-language answer
  when it exceeded 80 characters, even when it contained an explicit urgency/timing phrase.
- **Change:** Allow long answers with an explicit urgency hint while continuing to reject long,
  unrelated text and care-only answers.
- **Regression evidence:** The new test failed before the change and passed afterward. The focused
  extraction file has 9 passing tests; the non-telephony backend suite has 207 passing tests.
- **Manual evidence:** The same long synthetic answer advanced to the location question locally.

## Open gap: active intake is not restored after browser refresh

- **Severity:** Medium; user continuity and expected session behavior
- **Observed behavior:** Reloading an active local family session returned to the landing page.
  The backend exposes `GET /sessions/{session_id}` for a session snapshot, but the frontend does not
  restore the session ID and conversation in this flow.
- **Impact:** A family cannot continue the visible conversation after a refresh, even though server
  retention may keep the underlying session until its configured expiry.
- **Disposition:** Not changed. Persisting a session identifier in browser storage changes privacy
  and lifecycle expectations; product owner should decide whether same-tab resume is desired and
  what consent and clearing behavior should apply.

## Verification blockers and advisories

- The optional telephony test module did not collect because `loguru` is missing. No optional audio
  or telephony dependencies were installed.
- Staff/provider role actions were not tested because no authorized test accounts were available.
- The frontend build succeeds but emits a bundle-size advisory (502.20 kB main chunk vs. 500 kB).
- Physical microphone capture and live external integrations were not tested.

No deployment, commit, push, secret change, or production data operation was performed.
