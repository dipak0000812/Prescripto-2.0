import { formatRequestStatusLabel, type RequestEventItem } from "./api";

const MILESTONE_ORDER = [
  "submitted",
  "seen_by_admin",
  "approved_by_admin",
  "sent_to_provider",
  "seen_by_provider",
  "accepted_by_provider",
] as const;

export function RequestTimeline({
  currentStatus,
  events,
}: {
  currentStatus: string;
  events: RequestEventItem[];
}) {
  const reachedSet = new Set(events.map((item) => item.event));
  reachedSet.add(currentStatus);

  return (
    <div className="track-timeline">
      <div className="portal-actions" style={{ marginBottom: "10px" }}>
        {MILESTONE_ORDER.map((stage) => {
          const isReached = reachedSet.has(stage) || currentStatus === stage;
          return (
            <span
              key={stage}
              className={`status-tag ${isReached ? `status-${stage}` : ""}`}
              style={!isReached ? { opacity: 0.45 } : undefined}
            >
              {stage}
            </span>
          );
        })}
      </div>

      {events.length === 0 ? (
        <p className="portal-muted">No status events recorded yet.</p>
      ) : (
        <ul>
          {events.map((ev) => (
            <li key={ev.id}>
              <div>
                <strong>{formatRequestStatusLabel(ev.event)}</strong>{" "}
                {ev.actor_role ? (
                  <span className="portal-cell-sub">({ev.actor_role})</span>
                ) : null}
                {ev.notes ? <div className="portal-cell-sub">{ev.notes}</div> : null}
              </div>
              <span>{new Date(ev.created_at).toLocaleString()}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default RequestTimeline;
