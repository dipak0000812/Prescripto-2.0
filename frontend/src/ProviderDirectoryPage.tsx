import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  createCareRequest,
  fetchPatientProfile,
  getPublicProviderProfile,
  joinProviderWaitlist,
  listPublicProviders,
  type CareRequestDetail,
  type PublicProviderProfile,
} from "./api";
import { useAuthSession } from "./authContext";
import NotificationBell from "./NotificationBell";
import { PortalHeader } from "./PortalPages";
import { isPatientIdentity } from "./routing";
import "./PortalPages.css";

function defaultStartDate(): string {
  const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
  return tomorrow.toISOString().slice(0, 10);
}

function resolveProviderAddress(provider: PublicProviderProfile) {
  return {
    street: provider.address?.street ?? provider.street ?? "",
    city: provider.address?.city ?? provider.city ?? "",
    state: provider.address?.state ?? provider.state ?? "",
    postal_code: provider.address?.postal_code ?? provider.postal_code ?? "",
  };
}

function isProviderVerified(provider: PublicProviderProfile): boolean {
  return Boolean(
    provider.verified_badge ??
      provider.verified ??
      provider.verification_status === "verified",
  );
}

export function ProviderProfileView({
  provider,
  startDate,
  endDate,
  onStartDateChange,
  onEndDateChange,
  careSummary,
  onCareSummaryChange,
  patientName,
  onPatientNameChange,
  patientPhone,
  onPatientPhoneChange,
  patientEmail,
  onPatientEmailChange,
  consentChecked,
  onConsentChange,
  onSubmitRequest,
  onJoinWaitlist,
  onBrowseOtherProviders,
  submitting,
  joiningWaitlist,
  authenticatedAsPatient,
  error,
  waitlistSuccess,
  createdRequest,
  onGoToDashboard,
  onTrackCode,
  onBack,
  headerActions,
}: {
  provider: PublicProviderProfile;
  startDate: string;
  endDate: string;
  onStartDateChange: (value: string) => void;
  onEndDateChange: (value: string) => void;
  careSummary: string;
  onCareSummaryChange: (value: string) => void;
  patientName: string;
  onPatientNameChange: (value: string) => void;
  patientPhone: string;
  onPatientPhoneChange: (value: string) => void;
  patientEmail: string;
  onPatientEmailChange: (value: string) => void;
  consentChecked: boolean;
  onConsentChange: (checked: boolean) => void;
  onSubmitRequest: () => void;
  onJoinWaitlist: () => void;
  onBrowseOtherProviders: () => void;
  submitting: boolean;
  joiningWaitlist: boolean;
  authenticatedAsPatient: boolean;
  error: string | null;
  waitlistSuccess: string | null;
  createdRequest: CareRequestDetail | null;
  onGoToDashboard: () => void;
  onTrackCode: (code: string) => void;
  onBack: () => void;
  headerActions?: React.ReactNode;
}) {
  const isBooked = provider.availability_status === "booked_until";
  const availabilityLabel = isBooked
    ? `Booked until ${provider.booked_until ?? "further notice"}`
    : "Available";
  const addr = resolveProviderAddress(provider);
  const serviceAreas = provider.service_areas ?? [];
  const careLevels = provider.care_levels ?? [];
  const languages = provider.languages ?? [];
  const supports = provider.supports ?? {};
  const amenities = provider.amenities ?? [];
  const paymentOptions = provider.payment_options ?? [];
  const pricingMin = provider.pricing?.monthly_min ?? 0;
  const pricingMax = provider.pricing?.monthly_max ?? 0;
  const capacity = provider.capacity ?? 1;

  function handleFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmitRequest();
  }

  return (
    <div className="portal-shell">
      <PortalHeader
        title={provider.name}
        description="Verified elder-care provider profile, transparent pricing, and real-time slot availability."
        onBack={onBack}
        actions={headerActions}
      />

      <main className="portal-main portal-content">
        <section className="portal-card">
          <div className="portal-section-header">
            <div>
              <div className="portal-actions">
                {isProviderVerified(provider) ? (
                  <span className="status-tag status-approved">Verified</span>
                ) : null}
                <span className={`status-tag ${isBooked ? "status-pending" : "status-accepted"}`}>
                  {availabilityLabel}
                </span>
                <span className="status-tag">Capacity: {capacity} concurrent</span>
              </div>
              <h2 style={{ marginTop: "10px" }}>{provider.name}</h2>
              <p className="portal-muted">
                {provider.provider_type.replaceAll("_", " ")} ·{" "}
                {[addr.street, addr.city, addr.state, addr.postal_code]
                  .filter(Boolean)
                  .join(", ")}
              </p>
            </div>
            <div className="portal-actions">
              {provider.contact_email ? (
                <a
                  className="portal-secondary"
                  href={`mailto:${provider.contact_email}?subject=${encodeURIComponent(
                    `Care inquiry for ${provider.name}`,
                  )}`}
                >
                  Contact provider
                </a>
              ) : null}
              <button type="button" className="portal-secondary-button" onClick={onBrowseOtherProviders}>
                All providers
              </button>
            </div>
          </div>

          {provider.bio ? <p style={{ marginBottom: "16px" }}>{provider.bio}</p> : null}

          <dl className="portal-detail-grid">
            <dt>Monthly fee band</dt>
            <dd>
              ₹{pricingMin.toLocaleString("en-IN")} – ₹{pricingMax.toLocaleString("en-IN")} / month
            </dd>
            <dt>Service area</dt>
            <dd>
              {provider.service_area_km ?? 15} km radius
              {serviceAreas.length > 0 ? ` (${serviceAreas.join(", ")})` : ""}
            </dd>
            <dt>Specialties & care levels</dt>
            <dd>{careLevels.join(", ") || "Elder care support"}</dd>
            <dt>Languages</dt>
            <dd>{languages.join(", ") || "—"}</dd>
            <dt>Capabilities</dt>
            <dd>
              {Object.entries(supports)
                .filter(([, enabled]) => enabled)
                .map(([key]) => key.replaceAll("_", " "))
                .join(", ") || "Standard care"}
            </dd>
            <dt>Amenities & payment</dt>
            <dd>{[...amenities, ...paymentOptions].join(", ") || "Contact for details"}</dd>
          </dl>
        </section>

        {error ? (
          <div className="portal-error-banner" role="alert">
            <span>{error}</span>
          </div>
        ) : null}

        {waitlistSuccess ? (
          <section className="portal-card">
            <p className="portal-success" role="status">
              {waitlistSuccess}
            </p>
            <div className="portal-actions">
              <button type="button" className="portal-primary" onClick={onGoToDashboard}>
                View My Waitlist & Dashboard
              </button>
              <button type="button" className="portal-secondary" onClick={onBrowseOtherProviders}>
                Pick another recommended provider
              </button>
            </div>
          </section>
        ) : null}

        {createdRequest ? (
          <section className="portal-card">
            <h2>Care request submitted</h2>
            <p className="portal-success" role="status">
              Permanent Request ID: <code>{createdRequest.request_code ?? createdRequest.tracking_code}</code>
            </p>
            {createdRequest.availability_warning ? (
              <p className="portal-review-note" role="note">
                {createdRequest.availability_warning}
              </p>
            ) : null}
            <p className="portal-muted">
              An administrator will review and forward your request to {provider.name}. Track status changes live from your dashboard or the tracking page.
            </p>
            <div className="portal-actions">
              <button type="button" className="portal-primary" onClick={onGoToDashboard}>
                Open My Dashboard
              </button>
              <button
                type="button"
                className="portal-secondary"
                onClick={() =>
                  onTrackCode(createdRequest.request_code ?? createdRequest.tracking_code ?? "")
                }
              >
                Track Request Status
              </button>
            </div>
          </section>
        ) : (
          <section className="portal-card">
            <h2>Request care from {provider.name}</h2>
            <p className="portal-muted">
              {isBooked
                ? `This provider currently appears booked until ${provider.booked_until ?? "later"}. You can join the waitlist for your dates, explore another provider, or submit a request for admin review.`
                : "Select your preferred care dates and share explicit consent. Patient sign-in is required before submitting a booking request."}
            </p>

            {isBooked ? (
              <div className="portal-actions" style={{ marginBottom: "16px" }}>
                <button
                  type="button"
                  className="portal-primary"
                  disabled={joiningWaitlist}
                  onClick={onJoinWaitlist}
                >
                  {joiningWaitlist ? "Joining waitlist…" : "Join waitlist for these dates"}
                </button>
                <button
                  type="button"
                  className="portal-secondary"
                  onClick={onBrowseOtherProviders}
                >
                  Pick another recommended provider
                </button>
              </div>
            ) : null}

            <form className="portal-form" onSubmit={handleFormSubmit}>
              <label>
                Care start date
                <input
                  type="date"
                  required
                  value={startDate}
                  onChange={(event) => onStartDateChange(event.target.value)}
                />
              </label>
              <label>
                Care end date (optional)
                <input
                  type="date"
                  min={startDate}
                  value={endDate}
                  onChange={(event) => onEndDateChange(event.target.value)}
                />
              </label>
              <label>
                Patient or primary contact name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={255}
                  placeholder="Full name"
                  value={patientName}
                  onChange={(event) => onPatientNameChange(event.target.value)}
                />
              </label>
              <label>
                Mobile phone (India)
                <input
                  type="tel"
                  required
                  placeholder="+91 98220 01122"
                  value={patientPhone}
                  onChange={(event) => onPatientPhoneChange(event.target.value)}
                />
              </label>
              <label className="portal-wide">
                Email (optional, for status updates)
                <input
                  type="email"
                  placeholder="name@example.org"
                  value={patientEmail}
                  onChange={(event) => onPatientEmailChange(event.target.value)}
                />
              </label>
              <label className="portal-wide">
                Short care summary
                <textarea
                  rows={3}
                  required
                  minLength={5}
                  maxLength={2000}
                  placeholder="Briefly describe mobility, nursing, or daily support needs…"
                  value={careSummary}
                  onChange={(event) => onCareSummaryChange(event.target.value)}
                />
              </label>
              <label className="portal-wide" style={{ display: "flex", gap: "10px", alignItems: "center" }}>
                <input
                  type="checkbox"
                  style={{ width: "auto", minHeight: "auto" }}
                  checked={consentChecked}
                  onChange={(event) => onConsentChange(event.target.checked)}
                />
                <span>
                  I consent to Zenkai sharing this care summary and contact information with administrators and {provider.name}.
                </span>
              </label>
              <div className="portal-wide portal-actions">
                <button
                  type="submit"
                  className="portal-primary"
                  disabled={submitting || !consentChecked}
                >
                  {submitting
                    ? "Submitting…"
                    : authenticatedAsPatient
                      ? "Submit care request"
                      : "Sign in as patient & submit request"}
                </button>
              </div>
            </form>
          </section>
        )}
      </main>
    </div>
  );
}

export function ProviderProfilePage({
  providerId,
  onBack,
  onSelectProvider,
  onGoToDashboard,
  onTrackCode,
  onRequestPatientAuth,
}: {
  providerId: string;
  onBack: () => void;
  onSelectProvider: (id: string) => void;
  onGoToDashboard: () => void;
  onTrackCode: (code: string) => void;
  onRequestPatientAuth: () => Promise<boolean>;
}) {
  const auth = useAuthSession();
  const [provider, setProvider] = useState<PublicProviderProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [startDate, setStartDate] = useState(defaultStartDate);
  const [endDate, setEndDate] = useState("");
  const [careSummary, setCareSummary] = useState("");
  const [patientName, setPatientName] = useState("");
  const [patientPhone, setPatientPhone] = useState("");
  const [patientEmail, setPatientEmail] = useState("");
  const [consentChecked, setConsentChecked] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [joiningWaitlist, setJoiningWaitlist] = useState(false);
  const [waitlistSuccess, setWaitlistSuccess] = useState<string | null>(null);
  const [createdRequest, setCreatedRequest] = useState<CareRequestDetail | null>(null);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getPublicProviderProfile(providerId, {
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setProvider(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load provider profile");
    } finally {
      setLoading(false);
    }
  }, [providerId, startDate, endDate]);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  const authenticatedAsPatient =
    auth.authenticated && isPatientIdentity({ roles: auth.roles, permissions: auth.permissions });

  useEffect(() => {
    if (!authenticatedAsPatient) {
      return;
    }
    let active = true;
    void fetchPatientProfile(auth.getAccessToken)
      .then((profile) => {
        if (!active) {
          return;
        }
        const savedName =
          typeof profile.display_name === "string"
            ? profile.display_name
            : typeof profile.patient_name === "string"
              ? profile.patient_name
              : auth.userName ?? "";
        const savedPhone = typeof profile.phone === "string" ? profile.phone : "";
        if (savedName) {
          setPatientName((curr) => curr || savedName);
        }
        if (savedPhone) {
          setPatientPhone((curr) => curr || savedPhone);
        }
      })
      .catch(() => {
        if (active && auth.userName) {
          setPatientName((curr) => curr || auth.userName || "");
        }
      });
    return () => {
      active = false;
    };
  }, [authenticatedAsPatient, auth.getAccessToken, auth.userName]);

  async function ensurePatientSignedIn(): Promise<boolean> {
    if (auth.authenticated) {
      if (!authenticatedAsPatient) {
        setError("Sign out of your portal account and sign in as a patient to request care.");
        return false;
      }
      return true;
    }
    return onRequestPatientAuth();
  }

  async function handleStartDateChange(value: string) {
    setStartDate(value);
    if (endDate && value && endDate < value) {
      setEndDate("");
    }
  }

  async function submitWithCurrentState() {
    if (!provider) {
      return;
    }
    setError(null);
    const ready = await ensurePatientSignedIn();
    if (!ready) {
      return;
    }
    setSubmitting(true);
    try {
      const created = await createCareRequest(
        {
          provider_id: provider.id,
          care_start_date: startDate,
          care_end_date: endDate.trim() || null,
          care_summary: careSummary.trim(),
          consent_to_share: consentChecked,
          patient_name: patientName.trim(),
          patient_phone: patientPhone.trim(),
          patient_email: patientEmail.trim() || null,
        },
        auth.getAccessToken,
      );
      setCreatedRequest(created);
      await loadProfile();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to submit care request");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleWaitlist() {
    if (!provider) {
      return;
    }
    if (!startDate.trim()) {
      setError("Choose your preferred care start date before joining the waitlist.");
      return;
    }
    setError(null);
    const ready = await ensurePatientSignedIn();
    if (!ready) {
      return;
    }
    setJoiningWaitlist(true);
    try {
      const entry = await joinProviderWaitlist(
        provider.id,
        {
          care_start_date: startDate,
          care_end_date: endDate.trim() || null,
        },
        auth.getAccessToken,
      );
      setWaitlistSuccess(
        `Joined waitlist for ${provider.name} (${entry.care_start_date ?? "upcoming dates"}). We will notify you immediately when an opening becomes available.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to join waitlist");
    } finally {
      setJoiningWaitlist(false);
    }
  }

  if (loading && !provider) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Provider Profile" description="Loading verified care provider details…" onBack={onBack} />
        <main className="portal-main">
          <div className="portal-skeleton-card" aria-busy="true" />
        </main>
      </div>
    );
  }

  if (!provider) {
    return (
      <div className="portal-shell">
        <PortalHeader title="Provider Profile" description="Provider lookup" onBack={onBack} />
        <main className="portal-main">
          <div className="portal-error-banner" role="alert">
            <span>{error ?? "Provider profile was not found."}</span>
            <button type="button" className="portal-secondary-button" onClick={() => void loadProfile()}>
              Retry
            </button>
          </div>
        </main>
      </div>
    );
  }

  return (
    <ProviderProfileView
      provider={provider}
      startDate={startDate}
      endDate={endDate}
      onStartDateChange={(value) => void handleStartDateChange(value)}
      onEndDateChange={setEndDate}
      careSummary={careSummary}
      onCareSummaryChange={setCareSummary}
      patientName={patientName}
      onPatientNameChange={setPatientName}
      patientPhone={patientPhone}
      onPatientPhoneChange={setPatientPhone}
      patientEmail={patientEmail}
      onPatientEmailChange={setPatientEmail}
      consentChecked={consentChecked}
      onConsentChange={setConsentChecked}
      onSubmitRequest={() => void submitWithCurrentState()}
      onJoinWaitlist={() => void handleWaitlist()}
      onBrowseOtherProviders={() => onSelectProvider("")}
      submitting={submitting}
      joiningWaitlist={joiningWaitlist}
      authenticatedAsPatient={authenticatedAsPatient}
      error={error}
      waitlistSuccess={waitlistSuccess}
      createdRequest={createdRequest}
      onGoToDashboard={onGoToDashboard}
      onTrackCode={onTrackCode}
      onBack={onBack}
      headerActions={
        <div className="portal-header-actions">
          {auth.authenticated ? <NotificationBell /> : null}
          {auth.authenticated && authenticatedAsPatient ? (
            <button type="button" className="portal-primary" onClick={onGoToDashboard}>
              My Dashboard
            </button>
          ) : null}
        </div>
      }
    />
  );
}

export function ProviderDirectoryCard({
  provider,
  onSelectProvider,
}: {
  provider: PublicProviderProfile;
  onSelectProvider: (id: string) => void;
}) {
  const booked = provider.availability_status === "booked_until";
  const addr = resolveProviderAddress(provider);
  const pricingMin = provider.pricing?.monthly_min ?? 0;
  const pricingMax = provider.pricing?.monthly_max ?? 0;
  return (
    <article className="portal-card">
      <div className="portal-section-header">
        <div>
          <div className="portal-actions">
            {isProviderVerified(provider) ? (
              <span className="status-tag status-approved">Verified</span>
            ) : null}
            <span className={`status-tag ${booked ? "status-pending" : "status-accepted"}`}>
              {booked ? `Booked until ${provider.booked_until ?? "later"}` : "Available"}
            </span>
          </div>
          <h3 style={{ marginTop: "8px" }}>{provider.name}</h3>
          <p className="portal-muted">
            {provider.provider_type.replaceAll("_", " ")} · {addr.city} {addr.state}{" "}
            {addr.postal_code} · ₹{pricingMin.toLocaleString("en-IN")}–₹
            {pricingMax.toLocaleString("en-IN")}/month
          </p>
          {provider.bio ? <p>{provider.bio}</p> : null}
        </div>
        <div className="portal-actions">
          {provider.contact_email ? (
            <a
              className="portal-secondary"
              href={`mailto:${provider.contact_email}?subject=${encodeURIComponent(
                `Care inquiry for ${provider.name}`,
              )}`}
            >
              Contact provider
            </a>
          ) : null}
          <button
            type="button"
            className="portal-primary"
            onClick={() => onSelectProvider(provider.id)}
          >
            {booked ? "View profile / Join waitlist" : "View profile & request care"}
          </button>
        </div>
      </div>
    </article>
  );
}
export function ProviderDirectoryPage({
  onBack,
  onSelectProvider,
  onStartCare,
  onGoToDashboard,
}: {
  onBack: () => void;
  onSelectProvider: (id: string) => void;
  onStartCare: () => void;
  onGoToDashboard: () => void;
}) {
  const auth = useAuthSession();
  const [providers, setProviders] = useState<PublicProviderProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [city, setCity] = useState("");
  const [providerType, setProviderType] = useState("all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const loadDirectory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listPublicProviders({
        q: query,
        city,
        provider_type: providerType,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setProviders(items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load verified providers");
    } finally {
      setLoading(false);
    }
  }, [query, city, providerType, startDate, endDate]);

  useEffect(() => {
    void loadDirectory();
  }, [loadDirectory]);

  const isPatient =
    auth.authenticated && isPatientIdentity({ roles: auth.roles, permissions: auth.permissions });

  return (
    <div className="portal-shell">
      <PortalHeader
        title="Verified Care Providers"
        description="Search verified elder-care organizations, check live slot availability, and open full provider profiles."
        onBack={onBack}
        actions={
          <div className="portal-header-actions">
            {auth.authenticated ? <NotificationBell /> : null}
            {isPatient ? (
              <button type="button" className="portal-secondary-button" onClick={onGoToDashboard}>
                My Dashboard
              </button>
            ) : null}
            <button type="button" className="portal-primary" onClick={onStartCare}>
              AI Care Navigator
            </button>
          </div>
        }
      />

      <main className="portal-main portal-content">
        <section className="portal-card">
          <div className="portal-filter-row">
            <input
              type="search"
              className="portal-search-input"
              placeholder="Search provider name, bio, specialty…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search providers"
            />
            <input
              type="text"
              className="portal-search-input"
              placeholder="City (e.g., Pune)"
              value={city}
              onChange={(event) => setCity(event.target.value)}
              aria-label="Filter by city"
            />
            <select
              value={providerType}
              onChange={(event) => setProviderType(event.target.value)}
              aria-label="Filter by care type"
            >
              <option value="all">All care types</option>
              <option value="home_care">Home care</option>
              <option value="skilled_nursing">Skilled nursing</option>
              <option value="memory_care">Memory care</option>
              <option value="assisted_living">Assisted living</option>
              <option value="hospice">Palliative care</option>
              <option value="respite">Respite care</option>
            </select>
            <input
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
              aria-label="Preferred care start date"
            />
            <input
              type="date"
              value={endDate}
              min={startDate || undefined}
              onChange={(event) => setEndDate(event.target.value)}
              aria-label="Preferred care end date"
            />
          </div>
        </section>

        {error ? (
          <div className="portal-error-banner" role="alert">
            <span>{error}</span>
            <button type="button" className="portal-secondary-button" onClick={() => void loadDirectory()}>
              Retry
            </button>
          </div>
        ) : null}

        {loading && providers.length === 0 ? (
          <section className="admin-stat-grid" aria-busy="true">
            <div className="portal-skeleton-card" />
            <div className="portal-skeleton-card" />
          </section>
        ) : providers.length === 0 ? (
          <section className="portal-card">
            <p className="portal-empty-state">No verified providers matched these filters yet.</p>
          </section>
        ) : (
          <div className="portal-application-list">
            {providers.map((provider) => (
              <ProviderDirectoryCard
                key={provider.id}
                provider={provider}
                onSelectProvider={onSelectProvider}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

export default ProviderDirectoryPage;
