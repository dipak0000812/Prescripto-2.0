import { useCallback, useEffect, useState, type FormEvent } from "react";

import { getRequestStatus, type RequestTrackingStatus } from "./api";
import { PortalHeader } from "./PortalPages";
import "./PortalPages.css";

type TrackRequestViewProps = {
  codeInput: string;
  onCodeInputChange: (value: string) => void;
  onLookup: (code?: string) => void;
  onBack: () => void;
  onStartCare?: () => void;
  loading: boolean;
  error: string | null;
  result: RequestTrackingStatus | null;
};

function formatStatusLabel(status: string): string {
  switch (status) {
    case "accepted":
    case "accepted_by_provider":
    case "provider_accepted":
      return "Accepted by provider";
    case "rejected":
    case "rejected_by_provider":
    case "provider_declined":
      return "Declined by provider";
    case "rejected_by_admin":
      return "Declined by administrator";
    case "approved_by_admin":
      return "Approved by administrator";
    case "seen_by_admin":
      return "Reviewed by administrator";
    case "sent_to_provider":
      return "Sent to provider";
    case "seen_by_provider":
      return "Viewed by provider";
    case "provider_unavailable":
      return "Provider unavailable";
    case "complaint_raised":
      return "Emergency complaint raised";
    case "withdrawn":
      return "Withdrawn";
    case "cancelled":
      return "Cancelled";
    case "completed":
      return "Completed";
    case "submitted":
      return "Submitted for review";
    default:
      return "Pending provider response";
  }
}

export function TrackRequestView({
  codeInput,
  onCodeInputChange,
  onLookup,
  onBack,
  onStartCare,
  loading,
  error,
  result,
}: TrackRequestViewProps) {
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onLookup(codeInput);
  }

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Track Care Request"
        description="Enter a permanent Request ID (ZK-YYYY-NNNNNN) or tracking code to see live status milestones without signing in."
        onBack={onBack}
        actions={
          onStartCare ? (
            <button type="button" className="portal-primary" onClick={onStartCare}>
              Start New Care Intake
            </button>
          ) : null
        }
      />

      <main className="portal-main">
        <section className="portal-card">
          <form className="track-form-row" onSubmit={handleSubmit}>
            <label className="track-form-field">
              Request ID or tracking code
              <input
                required
                placeholder="ZK-2026-000123 or ZNK-XXXXXXXX"
                value={codeInput}
                onChange={(event) => onCodeInputChange(event.target.value.toUpperCase())}
              />
            </label>
            <button type="submit" className="portal-primary" disabled={loading || !codeInput.trim()}>
              {loading ? "Checking…" : "Check status"}
            </button>
          </form>

          {error ? (
            <div className="portal-error-banner" role="alert">
              <span>{error}</span>
              <button
                type="button"
                className="portal-secondary-button"
                onClick={() => onLookup(codeInput)}
              >
                Retry
              </button>
            </div>
          ) : null}

          {result ? (
            <div className="track-result-panel">
              <div className="portal-section-header">
                <div>
                  <h3>
                    Request Reference{" "}
                    <code>{result.request_code ?? result.tracking_code}</code>
                  </h3>
                  <p className="portal-muted">
                    {result.provider_name
                      ? `Matched provider: ${result.provider_name}`
                      : "Care provider assignment"}
                  </p>
                </div>
                <span className={`status-tag status-${result.raw_status}`}>
                  {formatStatusLabel(result.raw_status || result.status)}
                </span>
              </div>

              <dl className="portal-detail-grid">
                <dt>Submitted</dt>
                <dd>{new Date(result.submitted_at).toLocaleString()}</dd>
                <dt>Last updated</dt>
                <dd>{new Date(result.updated_at).toLocaleString()}</dd>
                {result.responded_at ? (
                  <>
                    <dt>Provider responded</dt>
                    <dd>{new Date(result.responded_at).toLocaleString()}</dd>
                  </>
                ) : null}
              </dl>

              {result.timeline.length > 0 ? (
                <div className="track-timeline">
                  <h4>Status timeline</h4>
                  <ul>
                    {result.timeline.map((step, index) => (
                      <li key={`${step.status}-${index}`}>
                        <div>
                          <strong>{step.status.replaceAll("_", " ")}</strong>
                          {step.actor_role ? (
                            <span className="portal-cell-sub"> ({step.actor_role})</span>
                          ) : null}
                          {step.note ? <div className="portal-cell-sub">{step.note}</div> : null}
                        </div>
                        <span>{new Date(step.timestamp).toLocaleString()}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : !loading && !error ? (
            <p className="portal-empty-state">
              Paste a tracking code (for example <code>ZNK-1A2B3C4D</code>) to check whether the provider has responded.
            </p>
          ) : null}
        </section>
      </main>
    </div>
  );
}

export function TrackRequestPage({
  initialCode = "",
  onBack,
  onStartCare,
}: {
  initialCode?: string;
  onBack: () => void;
  onStartCare: () => void;
}) {
  const [codeInput, setCodeInput] = useState(initialCode.toUpperCase());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RequestTrackingStatus | null>(null);

  const runLookup = useCallback(async (overrideCode?: string) => {
    const code = (overrideCode ?? codeInput).trim().toUpperCase();
    if (!code) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const status = await getRequestStatus(code);
      setResult(status);
    } catch (cause) {
      setResult(null);
      setError(cause instanceof Error ? cause.message : "Unable to check request status");
    } finally {
      setLoading(false);
    }
  }, [codeInput]);

  useEffect(() => {
    if (initialCode.trim()) {
      void runLookup(initialCode.trim());
    }
  }, [initialCode, runLookup]);

  return (
    <TrackRequestView
      codeInput={codeInput}
      onCodeInputChange={setCodeInput}
      onLookup={(code) => void runLookup(code)}
      onBack={onBack}
      onStartCare={onStartCare}
      loading={loading}
      error={error}
      result={result}
    />
  );
}

export default TrackRequestPage;
