import type { AdminAnalytics } from "./api";

export type AnalyticsStatusFilter = "all" | "created" | "accepted" | "rejected";

type DayPoint = { day: string; count: number };

type Props = {
  analytics: AdminAnalytics | null;
  days: number;
  statusFilter: AnalyticsStatusFilter;
  loading?: boolean;
};

function formatDayLabel(dayIso: string): string {
  const date = new Date(`${dayIso}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) {
    return dayIso;
  }
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
}

function SeriesSvgChart({
  title,
  series,
  color,
  unitLabel,
  emptyLabel,
}: {
  title: string;
  series: DayPoint[];
  color: string;
  unitLabel: string;
  emptyLabel: string;
}) {
  const total = series.reduce((sum, item) => sum + item.count, 0);
  const maxValue = Math.max(...series.map((item) => item.count), 0);
  const chartWidth = 420;
  const chartHeight = 110;
  const baselineY = 92;
  const maxBarHeight = 76;
  const stepWidth = series.length > 0 ? chartWidth / series.length : chartWidth;
  const barWidth = Math.max(2, Math.min(18, stepWidth * 0.72));

  return (
    <div className="admin-chart-card">
      <div className="admin-chart-header">
        <div>
          <h3>{title}</h3>
          <span className="admin-chart-subtitle">{series.length} days</span>
        </div>
        <strong className="admin-chart-total">
          {total} {unitLabel}
        </strong>
      </div>
      {series.length === 0 ? (
        <p className="portal-muted">{emptyLabel}</p>
      ) : (
        <>
          <svg
            className="admin-svg-chart"
            viewBox={`0 0 ${chartWidth} ${chartHeight}`}
            role="img"
            aria-label={`${title}: ${total} ${unitLabel}`}
          >
            <line x1="0" y1={baselineY} x2={chartWidth} y2={baselineY} stroke="#d4dce3" strokeWidth="1" />
            {series.map((point, index) => {
              const barHeight =
                maxValue > 0 && point.count > 0
                  ? Math.max(3, Math.round((point.count / maxValue) * maxBarHeight))
                  : 0;
              const x = index * stepWidth + (stepWidth - barWidth) / 2;
              const y = baselineY - barHeight;
              return (
                <g key={point.day}>
                  <title>{`${point.day}: ${point.count} ${unitLabel}`}</title>
                  <rect
                    x={x}
                    y={y}
                    width={barWidth}
                    height={barHeight}
                    rx="2"
                    fill={point.count > 0 ? color : "transparent"}
                  />
                </g>
              );
            })}
          </svg>
          <div className="admin-chart-axis">
            <span>{formatDayLabel(series[0].day)}</span>
            <span>Peak: {maxValue}</span>
            <span>{formatDayLabel(series[series.length - 1].day)}</span>
          </div>
        </>
      )}
    </div>
  );
}

function AcceptanceRateChart({ analytics }: { analytics: AdminAnalytics }) {
  const days = analytics.referrals_created;
  const acceptedMap = new Map(analytics.referrals_accepted.map((item) => [item.day, item.count]));
  const rejectedMap = new Map(analytics.referrals_rejected.map((item) => [item.day, item.count]));

  const rateSeries = days.map((point) => {
    const accepted = acceptedMap.get(point.day) ?? 0;
    const rejected = rejectedMap.get(point.day) ?? 0;
    const decided = accepted + rejected;
    const rate = decided > 0 ? Math.round((accepted / decided) * 100) : 0;
    return { day: point.day, count: rate, decided, accepted };
  });

  const totalAccepted = analytics.referrals_accepted.reduce((sum, item) => sum + item.count, 0);
  const totalRejected = analytics.referrals_rejected.reduce((sum, item) => sum + item.count, 0);
  const overallRate =
    totalAccepted + totalRejected > 0
      ? Math.round((totalAccepted / (totalAccepted + totalRejected)) * 100)
      : 0;

  const chartWidth = 420;
  const chartHeight = 110;
  const baselineY = 92;
  const maxBarHeight = 76;
  const stepWidth = rateSeries.length > 0 ? chartWidth / rateSeries.length : chartWidth;
  const barWidth = Math.max(2, Math.min(18, stepWidth * 0.72));

  return (
    <div className="admin-chart-card">
      <div className="admin-chart-header">
        <div>
          <h3>Referral acceptance rate</h3>
          <span className="admin-chart-subtitle">
            {totalAccepted} accepted / {totalRejected} rejected
          </span>
        </div>
        <strong className="admin-chart-total">{overallRate}%</strong>
      </div>
      {rateSeries.length === 0 ? (
        <p className="portal-muted">No referrals decided in this window.</p>
      ) : (
        <>
          <svg
            className="admin-svg-chart"
            viewBox={`0 0 ${chartWidth} ${chartHeight}`}
            role="img"
            aria-label={`Referral acceptance rate: ${overallRate}%`}
          >
            <line x1="0" y1={baselineY} x2={chartWidth} y2={baselineY} stroke="#d4dce3" strokeWidth="1" />
            {rateSeries.map((point, index) => {
              const barHeight =
                point.decided > 0 && point.count > 0
                  ? Math.max(3, Math.round((point.count / 100) * maxBarHeight))
                  : 0;
              const x = index * stepWidth + (stepWidth - barWidth) / 2;
              const y = baselineY - barHeight;
              return (
                <g key={point.day}>
                  <title>
                    {point.decided > 0
                      ? `${point.day}: ${point.count}% (${point.accepted}/${point.decided} decided)`
                      : `${point.day}: No decided referrals`}
                  </title>
                  <rect
                    x={x}
                    y={y}
                    width={barWidth}
                    height={barHeight}
                    rx="2"
                    fill={point.decided > 0 ? "#0f766e" : "transparent"}
                  />
                </g>
              );
            })}
          </svg>
          <div className="admin-chart-axis">
            <span>{formatDayLabel(rateSeries[0].day)}</span>
            <span>0% baseline</span>
            <span>{formatDayLabel(rateSeries[rateSeries.length - 1].day)}</span>
          </div>
        </>
      )}
    </div>
  );
}

export function AdminCharts({ analytics, days, statusFilter, loading = false }: Props) {
  if (loading && !analytics) {
    return (
      <div className="admin-charts-grid" aria-busy="true">
        <div className="portal-skeleton-card" />
        <div className="portal-skeleton-card" />
        <div className="portal-skeleton-card" />
        <div className="portal-skeleton-card" />
      </div>
    );
  }

  if (!analytics) {
    return <p className="portal-muted">No analytics data loaded for the last {days} days yet.</p>;
  }

  const referralSeries =
    statusFilter === "accepted"
      ? analytics.referrals_accepted
      : statusFilter === "rejected"
        ? analytics.referrals_rejected
        : analytics.referrals_created;

  const referralTitle =
    statusFilter === "accepted"
      ? "Referrals accepted"
      : statusFilter === "rejected"
        ? "Referrals rejected"
        : "Referrals created";

  const referralColor =
    statusFilter === "accepted"
      ? "#15803d"
      : statusFilter === "rejected"
        ? "#b91c1c"
        : "#1d4ed8";

  return (
    <div className="admin-charts-grid">
      <SeriesSvgChart
        title="Provider signups"
        series={analytics.provider_signups}
        color="#0f766e"
        unitLabel="signups"
        emptyLabel="No provider signups in this date range."
      />
      <SeriesSvgChart
        title="Applications submitted"
        series={analytics.applications_submitted}
        color="#0369a1"
        unitLabel="applications"
        emptyLabel="No applications submitted in this date range."
      />
      <SeriesSvgChart
        title={referralTitle}
        series={referralSeries}
        color={referralColor}
        unitLabel="referrals"
        emptyLabel="No referrals recorded in this date range."
      />
      <AcceptanceRateChart analytics={analytics} />
      <SeriesSvgChart
        title="Emergency complaints"
        series={analytics.complaints_created ?? []}
        color="#c2410c"
        unitLabel="complaints"
        emptyLabel="No complaints filed in this date range."
      />
    </div>
  );
}

export default AdminCharts;
