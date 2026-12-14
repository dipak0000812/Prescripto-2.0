import { getRuntimeConfig } from "./runtimeConfig";

const API_BASE =
  getRuntimeConfig().apiBaseUrl ??
  (typeof import.meta.env !== "undefined" ? import.meta.env.VITE_API_BASE_URL : undefined) ??
  (typeof import.meta.env !== "undefined" && import.meta.env.DEV ? "http://127.0.0.1:8001" : "");

export type IntakeRecord = Record<string, unknown> & {
  consent?: {
    consent_to_store_information?: boolean | null;
  };
};

export type SessionMessage = {
  role: string;
  content: string;
  created_at?: string;
};

export type MatchResult = {
  provider_id: string;
  provider_name: string;
  provider_type: string;
  city: string;
  state: string;
  postal_code: string;
  contact_email?: string | null;
  monthly_min: number;
  monthly_max: number;
  languages: string[];
  verification_status: string;
  score: number;
  rank: number;
  strengths: string[];
  concerns: string[];
};

export type SessionDetail = {
  session_id: string;
  state: string;
  status: string;
  intake: IntakeRecord;
  completion_percent: number;
  missing_fields: string[];
  messages: SessionMessage[];
  matches: MatchResult[];
  care_recommendation?: {
    primary: string;
    alternatives: string[];
    rationale: string;
  };
  referral?: {
    reference_id: string;
    tracking_code?: string | null;
    provider_id: string;
    status: string;
  };
  contact_verified: boolean;
};

export type OperatorSession = {
  session_id: string;
  state: string;
  status: string;
  completion_percent: number;
  missing_fields: string[];
  lead_score: number;
  lead_category: string;
  lead_breakdown: Record<string, number>;
  transcript: SessionMessage[];
  matches: MatchResult[];
  care_recommendation?: SessionDetail["care_recommendation"];
  referral?: {
    provider_id: string;
    status: string;
  };
};

export type GetAccessToken = () => Promise<string | null>;

export type ProviderApplicationSubmission = {
  organization_name: string;
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  website?: string;
  license_number: string;
  license_authority: string;
  profile: {
    provider_type: string;
    address: {
      street: string;
      city: string;
      state: string;
      postal_code: string;
    };
    service_area_km: number;
    care_levels: string[];
    supports: Record<string, boolean>;
    pricing: { monthly_min: number; monthly_max: number };
    payment_options: string[];
    languages: string[];
    amenities: string[];
    availability: { status: string };
    notes?: string;
  };
};

export type ProviderApplication = {
  id: string;
  organization_name: string;
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  website: string | null;
  license_number: string;
  license_authority: string;
  profile: ProviderApplicationSubmission["profile"];
  status: string;
  review_notes: string | null;
  rejection_reason?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  provider_id: string | null;
  created_at: string;
  updated_at?: string | null;
};

export type ProviderListing = {
  id: string;
  name: string;
  provider_type: string;
  city: string;
  state: string;
  postal_code: string;
  contact_phone: string;
  contact_email: string;
  website: string | null;
  verification_status: string;
  verified_at: string | null;
  is_active: boolean;
};

export type ReferralQueueItem = {
  referral_id: string;
  tracking_code?: string | null;
  session_id: string;
  status: string;
  submitted_at: string;
  updated_at: string;
  responded_at?: string | null;
  contact_verified: boolean;
  provider: {
    id: string;
    name: string;
    type: string;
    phone: string | null;
    email: string | null;
    website: string | null;
  };
  family: { name: string | null; phone: string | null; relationship: string | null };
  care_summary: {
    recipient_age: number | null;
    city: string | null;
    postal_code: string | null;
    care_types: string[];
    conditions: string[];
    urgency: string | null;
    monthly_budget_max: number | null;
    languages: string[];
    human_followup_required: boolean;
  };
};

export type ReferralProviderOption = {
  id: string;
  name: string;
  provider_type: string;
  city: string;
  state: string;
  postal_code: string;
  monthly_min: number;
  monthly_max: number;
  availability: string;
  languages: string[];
};

export type ProviderReferralItem = {
  referral_id: string;
  tracking_code?: string | null;
  status: string;
  submitted_at: string;
  updated_at: string;
  responded_at?: string | null;
  family: {
    name: string | null;
    phone: string | null;
    email?: string | null;
    relationship: string | null;
  };
  care_summary: {
    recipient_age: number | null;
    city: string | null;
    postal_code: string | null;
    care_types: string[];
    conditions: string[];
    urgency: string | null;
    monthly_budget_max: number | null;
    languages: string[];
  };
  response: string | null;
};

export type AccountSummary = {
  subject: string;
  email: string | null;
  name: string | null;
  roles: string[];
  permissions: string[];
};

export type InAppNotification = {
  id: string;
  type: string;
  title: string;
  body: string;
  resource_id: string | null;
  read_at: string | null;
  created_at: string;
};

export type AdminDashboard = {
  total_users: number;
  patients: number;
  providers: number;
  provider_counts: {
    verified: number;
    active: number;
    inactive: number;
    demo: number;
    total: number;
  };
  applications: Record<string, number>;
  referrals: Record<string, number>;
  new_providers_7d: number;
  new_providers_30d: number;
  new_referrals_7d: number;
  new_referrals_30d: number;
  acceptance_rate: number;
  signups_by_day: { day: string; count: number }[];
  referrals_by_day: { day: string; count: number }[];
};

export type AdminAnalytics = {
  days: number;
  from_date: string;
  to_date: string;
  provider_signups: { day: string; count: number }[];
  applications_submitted: { day: string; count: number }[];
  referrals_created: { day: string; count: number }[];
  referrals_accepted: { day: string; count: number }[];
  referrals_rejected: { day: string; count: number }[];
};

export type AdminUser = {
  subject: string;
  email: string | null;
  name: string | null;
  role: string;
  roles?: string[];
  is_active?: boolean;
  created_at: string;
};

export type PaginatedResponse<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

export type RequestTrackingStatus = {
  tracking_code: string;
  status: string;
  raw_status: string;
  provider_name: string | null;
  submitted_at: string;
  updated_at: string;
  responded_at: string | null;
  timeline: { status: string; timestamp: string }[];
};

export type LiveEvent = {
  type: string;
  timestamp: string;
  data: Record<string, unknown>;
};

export const COOKIE_AUTH_TOKEN = "__cookie_session__";

export type AuthTokenResponse = {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AccountSummary;
};

async function authErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
  } catch {
    return fallback;
  }
  return fallback;
}

export async function fetchAuthMe(accessToken?: string | null): Promise<AccountSummary | null> {
  const headers = new Headers();
  if (accessToken && accessToken !== COOKIE_AUTH_TOKEN) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  const response = await fetch(`${API_BASE}/auth/me`, {
    credentials: "include",
    cache: "no-store",
    headers,
  });
  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(await authErrorMessage(response, "Unable to restore your account"));
  }
  return response.json();
}

export async function authLogin(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await authErrorMessage(response, "Unable to sign in"));
  }
  return response.json();
}

export async function authSignup(payload: {
  email: string;
  password: string;
  full_name: string;
  role: "provider_applicant";
}): Promise<AuthTokenResponse> {
  const response = await fetch(`${API_BASE}/auth/signup`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await authErrorMessage(response, "Unable to create account"));
  }
  return response.json();
}

export async function authLogout(): Promise<void> {
  await fetch(`${API_BASE}/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
}

async function authorizedFetch(
  path: string,
  getAccessToken?: GetAccessToken,
  init: RequestInit = {},
  options: { allowAnonymous?: boolean } = {},
): Promise<Response> {
  const allowAnonymous = options.allowAnonymous ?? false;
  const headers = new Headers(init.headers);
  headers.delete("Authorization");
  if (getAccessToken) {
    const token = await getAccessToken();
    if (!token) {
      throw new Error("Unable to acquire an access token. Sign in again and retry.");
    }
    if (token !== COOKIE_AUTH_TOKEN) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  } else if (!allowAnonymous) {
    throw new Error("Authentication is required for this request.");
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: init.credentials ?? "include",
    headers,
  });
  if (
    response.status === 401 &&
    getAccessToken &&
    !init.signal?.aborted &&
    typeof window !== "undefined"
  ) {
    window.dispatchEvent(new CustomEvent("zenkai:auth-expired", { detail: { path } }));
  }
  return response;
}

async function apiErrorMessage(response: Response, fallback: string): Promise<string> {
  if (response.status === 401) {
    return "Your sign-in has expired. Sign in again to continue.";
  }
  if (response.status === 403) {
    return "Your account does not have permission to access this feature.";
  }
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
    if (Array.isArray(body.detail)) {
      const messages = body.detail
        .map((item) => {
          if (typeof item === "object" && item !== null && "msg" in item) {
            const raw = item.msg;
            if (typeof raw === "string" && raw.trim()) {
              return raw.replace(/^Value error,\s*/i, "");
            }
          }
          return null;
        })
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
  } catch {
    return fallback;
  }
  return fallback;
}

export async function syncAccount(
  getAccessToken: GetAccessToken,
  profile: { email?: string; name?: string },
): Promise<AccountSummary> {
  const response = await authorizedFetch("/account/sync", getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load your account"));
  }
  return response.json();
}

async function consumeSseStream(
  path: string,
  getAccessToken: GetAccessToken,
  onMessage: (eventType: string, data: string) => void,
  signal: AbortSignal,
  onConnected?: () => void,
): Promise<void> {
  const response = await authorizedFetch(path, getAccessToken, {
    signal,
    headers: { Accept: "text/event-stream" },
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to connect to live updates"));
  }
  if (!response.body) {
    throw new Error("Live event streaming is not supported in this browser");
  }
  onConnected?.();

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        return;
      }
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let eventEnd = buffer.indexOf("\n\n");
      while (eventEnd >= 0) {
        const block = buffer.slice(0, eventEnd);
        buffer = buffer.slice(eventEnd + 2);
        const eventType =
          block
            .split("\n")
            .find((line) => line.startsWith("event:"))
            ?.slice("event:".length)
            .trim() ?? "message";
        const data = block
          .split("\n")
          .find((line) => line.startsWith("data:"))
          ?.slice("data:".length)
          .trim();
        if (data) {
          onMessage(eventType, data);
        }
        eventEnd = buffer.indexOf("\n\n");
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export async function getNotifications(
  getAccessToken: GetAccessToken,
): Promise<{ items: InAppNotification[]; unread_count: number }> {
  const response = await authorizedFetch("/notifications", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load notifications"));
  }
  return response.json();
}

export async function streamNotifications(
  getAccessToken: GetAccessToken,
  onNotification: (notification: InAppNotification) => void,
  signal: AbortSignal,
): Promise<void> {
  await consumeSseStream(
    "/notifications/stream",
    getAccessToken,
    (eventType, data) => {
      if (eventType !== "notification") {
        return;
      }
      const parsed: unknown = JSON.parse(data);
      if (!isInAppNotification(parsed)) {
        throw new Error("The notification stream returned an invalid item");
      }
      onNotification(parsed);
    },
    signal,
  );
}

export async function streamLiveEvents(
  getAccessToken: GetAccessToken,
  onEvent: (event: LiveEvent) => void,
  signal: AbortSignal,
  onConnected?: () => void,
): Promise<void> {
  await consumeSseStream(
    "/events",
    getAccessToken,
    (_eventType, data) => {
      const parsed = JSON.parse(data) as LiveEvent;
      if (parsed && typeof parsed.type === "string") {
        onEvent(parsed);
      }
    },
    signal,
    onConnected,
  );
}

function isInAppNotification(value: unknown): value is InAppNotification {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const notification = value as Record<string, unknown>;
  return (
    typeof notification.id === "string" &&
    typeof notification.type === "string" &&
    typeof notification.title === "string" &&
    typeof notification.body === "string" &&
    (typeof notification.resource_id === "string" || notification.resource_id === null) &&
    (typeof notification.read_at === "string" || notification.read_at === null) &&
    typeof notification.created_at === "string"
  );
}

export async function markNotificationRead(
  notificationId: string,
  getAccessToken: GetAccessToken,
): Promise<InAppNotification> {
  const response = await authorizedFetch(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
    getAccessToken,
    { method: "PATCH" },
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to update notification"));
  }
  return response.json();
}

export async function getAdminDashboard(
  getAccessToken: GetAccessToken,
  days = 30,
): Promise<AdminDashboard> {
  const response = await authorizedFetch(`/admin/dashboard?days=${days}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load admin analytics"));
  }
  return response.json();
}

export async function getAdminAnalytics(
  getAccessToken: GetAccessToken,
  days = 30,
  fromDate = "",
  toDate = "",
): Promise<AdminAnalytics> {
  const params = new URLSearchParams({ days: String(days) });
  if (fromDate) {
    params.set("from", fromDate);
  }
  if (toDate) {
    params.set("to", toDate);
  }
  const response = await authorizedFetch(`/admin/analytics?${params}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load analytics series"));
  }
  return response.json();
}

export async function getAdminUsers(
  role: string,
  getAccessToken: GetAccessToken,
): Promise<AdminUser[]> {
  const query = new URLSearchParams({ role });
  const response = await authorizedFetch(`/admin/users?${query}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load user list"));
  }
  return response.json();
}

export async function getAdminUsersPage(
  getAccessToken: GetAccessToken,
  options: { role?: string; page?: number; page_size?: number } = {},
): Promise<PaginatedResponse<AdminUser>> {
  const query = new URLSearchParams({ page: String(options.page ?? 1) });
  if (options.role && options.role !== "all") {
    query.set("role", options.role);
  }
  if (options.page_size) {
    query.set("page_size", String(options.page_size));
  }
  const response = await authorizedFetch(`/admin/users?${query}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load users"));
  }
  return response.json();
}

export async function createSession(): Promise<{ session_id: string; greeting: string; state: string }> {
  const response = await fetch(`${API_BASE}/sessions`, {
    method: "POST",
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error("Failed to create session");
  }
  return response.json();
}

export async function sendMessage(
  sessionId: string,
  content: string,
): Promise<{
  content: string;
  state: string;
  intake: IntakeRecord;
  matches?: MatchResult[];
  care_recommendation?: SessionDetail["care_recommendation"];
}> {
  const response = await fetch(`${API_BASE}/sessions/${sessionId}/messages`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  if (!response.ok) {
    throw new Error("Failed to send message");
  }
  return response.json();
}

type StreamMessageResult = {
  content: string;
  state: string;
  intake: IntakeRecord;
  matches?: MatchResult[];
  care_recommendation?: SessionDetail["care_recommendation"];
};

function parseSseBlock(block: string): { event: string; data: Record<string, unknown> } | null {
  if (!block.trim()) {
    return null;
  }
  let event = "message";
  let dataText = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataText = line.slice(5).trim();
    }
  }
  if (!dataText) {
    return null;
  }
  return { event, data: JSON.parse(dataText) as Record<string, unknown> };
}

export async function sendMessageStream(
  sessionId: string,
  content: string,
  onToken: (text: string) => void,
): Promise<StreamMessageResult> {
  const response = await fetch(`${API_BASE}/sessions/${sessionId}/messages/stream`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  if (!response.ok) {
    if (response.status === 404) {
      throw new Error("Session expired — refresh the page to start a new conversation");
    }
    throw new Error("Failed to send message");
  }
  if (!response.body) {
    throw new Error("Streaming is not supported in this browser");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: StreamMessageResult | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const parsed = parseSseBlock(block);
      if (!parsed) {
        continue;
      }
      if (parsed.event === "token" && typeof parsed.data.text === "string") {
        onToken(parsed.data.text);
      } else if (parsed.event === "error") {
        throw new Error(String(parsed.data.detail ?? "Streaming failed"));
      } else if (parsed.event === "done") {
        result = {
          content: String(parsed.data.content ?? ""),
          state: String(parsed.data.state ?? ""),
          intake: parsed.data.intake as IntakeRecord,
          matches: parsed.data.matches as MatchResult[] | undefined,
          care_recommendation: parsed.data.care_recommendation as
            | SessionDetail["care_recommendation"]
            | undefined,
        };
      }
    }
  }

  if (!result) {
    throw new Error("Stream ended without a final response");
  }
  return result;
}

export async function getSession(sessionId: string): Promise<SessionDetail> {
  const response = await fetch(`${API_BASE}/sessions/${sessionId}`, {
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error("Failed to load session");
  }
  return response.json();
}

export async function confirmReferral(
  sessionId: string,
  shareConsent: boolean,
  getAccessToken?: GetAccessToken,
  allowAnonymous = true,
  sendDirectly = false,
): Promise<{ status: string; reference_id: string; tracking_code?: string | null }> {
  const response = await authorizedFetch(
    `/sessions/${sessionId}/confirm-referral`,
    getAccessToken,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        share_consent: shareConsent,
        send_directly: sendDirectly,
      }),
    },
    { allowAnonymous },
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Failed to confirm referral"));
  }
  return response.json();
}

export async function getRequestStatus(code: string): Promise<RequestTrackingStatus> {
  const query = new URLSearchParams({ code: code.trim().toUpperCase() });
  const response = await fetch(`${API_BASE}/requests/status?${query}`);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Care request tracking code not found"));
  }
  return response.json();
}

export async function getOperatorSession(
  sessionId: string,
  getAccessToken: GetAccessToken,
): Promise<OperatorSession> {
  const response = await authorizedFetch(`/operator/sessions/${sessionId}`, getAccessToken);
  if (!response.ok) {
    throw new Error("Failed to load operator view");
  }
  return response.json();
}

const INTAKE_FIELD_LABELS: Record<string, string> = {
  "caller.name": "Caller name",
  "caller.phone": "Contact phone",
  "caller.relationship_to_care_recipient": "Relationship to care recipient",
  "care_recipient.age": "Care recipient age",
  "location_preferences.postal_code": "City / PIN code",
  "care_needs": "Care needs",
  "timing.urgency": "Timing / urgency",
  "financial.monthly_budget_max": "Budget",
  "consent.consent_to_contact": "Consent to follow up",
};

export function intakeFieldLabel(field: string): string {
  return INTAKE_FIELD_LABELS[field] ?? field;
}

export function leadCategoryLabel(category: string): string {
  return category.replaceAll("_", " ");
}

export async function selectProvider(sessionId: string, providerId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/sessions/${sessionId}/select-provider`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider_id: providerId }),
  });
  if (!response.ok) {
    throw new Error("Failed to select provider");
  }
}

export async function startContactVerification(sessionId: string): Promise<{
  sent: boolean;
  verified: boolean;
  masked_phone?: string;
}> {
  const response = await fetch(
    `${API_BASE}/sessions/${sessionId}/contact-verification/start`,
    { method: "POST", credentials: "include" },
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to send a verification code"));
  }
  return response.json();
}

export async function checkContactVerification(
  sessionId: string,
  code: string,
): Promise<{ verified: boolean; attempts_remaining?: number }> {
  const response = await fetch(
    `${API_BASE}/sessions/${sessionId}/contact-verification/check`,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    },
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to verify the phone number"));
  }
  return response.json();
}

export async function submitProviderApplication(
  application: ProviderApplicationSubmission,
  getAccessToken: GetAccessToken,
): Promise<ProviderApplication> {
  const response = await authorizedFetch("/providers", getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(application),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to submit provider application"));
  }
  return response.json();
}

export async function getMyProviderApplications(
  getAccessToken: GetAccessToken,
): Promise<ProviderApplication[]> {
  const response = await authorizedFetch("/providers/mine", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load your applications"));
  }
  return response.json();
}

export async function getAdminProviderApplications(
  getAccessToken: GetAccessToken,
  status = "pending_review",
): Promise<ProviderApplication[]> {
  const query = new URLSearchParams({ status });
  const response = await authorizedFetch(
    `/admin/provider-applications?${query}`,
    getAccessToken,
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load provider applications"));
  }
  return response.json();
}

export async function getAdminProviderApplicationsPage(
  getAccessToken: GetAccessToken,
  options: { status?: string; q?: string; page?: number; page_size?: number } = {},
): Promise<PaginatedResponse<ProviderApplication>> {
  const query = new URLSearchParams({ page: String(options.page ?? 1) });
  if (options.status && options.status !== "all") {
    query.set("status", options.status);
  }
  if (options.q?.trim()) {
    query.set("q", options.q.trim());
  }
  if (options.page_size) {
    query.set("page_size", String(options.page_size));
  }
  const response = await authorizedFetch(`/admin/provider-applications?${query}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load provider applications"));
  }
  return response.json();
}

export async function getAdminProviderApplicationDetail(
  id: string,
  getAccessToken: GetAccessToken,
): Promise<ProviderApplication> {
  const response = await authorizedFetch(
    `/admin/provider-applications/${encodeURIComponent(id)}`,
    getAccessToken,
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load application details"));
  }
  return response.json();
}

export async function getStaffAccess(
  getAccessToken: GetAccessToken,
): Promise<{ permissions: string[] }> {
  const response = await authorizedFetch("/admin/access", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load staff permissions"));
  }
  return response.json();
}

export async function reviewProviderApplication(
  id: string,
  action: "approve" | "reject",
  notes: string,
  getAccessToken: GetAccessToken,
): Promise<ProviderApplication> {
  const response = await authorizedFetch(
    `/admin/provider-applications/${id}/${action}`,
    getAccessToken,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        action === "approve" ? { verification_notes: notes } : { reason: notes },
      ),
    },
  );
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to review application"));
  }
  return response.json();
}

export async function getAdminProviders(
  getAccessToken: GetAccessToken,
): Promise<ProviderListing[]> {
  const response = await authorizedFetch("/admin/providers", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load provider listings"));
  }
  return response.json();
}

export async function deactivateProvider(
  id: string,
  reason: string,
  getAccessToken: GetAccessToken,
): Promise<ProviderListing> {
  const response = await authorizedFetch(`/admin/providers/${id}/deactivate`, getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to deactivate provider"));
  }
  return response.json();
}

export async function getAdminReferrals(
  status: string,
  getAccessToken: GetAccessToken,
): Promise<ReferralQueueItem[]> {
  const query = new URLSearchParams({ status });
  const response = await authorizedFetch(`/admin/referrals?${query}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load referral queue"));
  }
  return response.json();
}

export async function getAdminReferralsPage(
  getAccessToken: GetAccessToken,
  options: { status?: string; provider_id?: string; page?: number; page_size?: number } = {},
): Promise<PaginatedResponse<ReferralQueueItem>> {
  const query = new URLSearchParams({ page: String(options.page ?? 1) });
  if (options.status && options.status !== "all") {
    query.set("status", options.status);
  }
  if (options.provider_id?.trim()) {
    query.set("provider_id", options.provider_id.trim());
  }
  if (options.page_size) {
    query.set("page_size", String(options.page_size));
  }
  const response = await authorizedFetch(`/admin/referrals?${query}`, getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load referral queue"));
  }
  return response.json();
}

export async function getAssignableReferralProviders(
  getAccessToken: GetAccessToken,
): Promise<ReferralProviderOption[]> {
  const response = await authorizedFetch("/admin/referrals/providers", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load approved providers"));
  }
  return response.json();
}

export async function assignAdminReferral(
  id: string,
  provider_id: string,
  notes: string,
  getAccessToken: GetAccessToken,
): Promise<ReferralQueueItem> {
  const response = await authorizedFetch(`/admin/referrals/${id}/assign`, getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider_id, notes }),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to assign provider"));
  }
  return response.json();
}

export async function sendAdminReferral(
  id: string,
  notes: string,
  getAccessToken: GetAccessToken,
): Promise<ReferralQueueItem> {
  const response = await authorizedFetch(`/admin/referrals/${id}/send`, getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes }),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to send referral to provider inbox"));
  }
  return response.json();
}

export async function updateAdminReferral(
  id: string,
  status: string,
  notes: string,
  getAccessToken: GetAccessToken,
): Promise<ReferralQueueItem> {
  const response = await authorizedFetch(`/admin/referrals/${id}/status`, getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, notes }),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to update referral"));
  }
  return response.json();
}

export async function getProviderReferrals(
  getAccessToken: GetAccessToken,
): Promise<ProviderReferralItem[]> {
  const response = await authorizedFetch("/provider/referrals", getAccessToken);
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to load provider referrals"));
  }
  return response.json();
}

export async function respondToProviderReferral(
  id: string,
  decision: "accept" | "reject" | "provider_accepted" | "provider_declined",
  noteText: string,
  getAccessToken: GetAccessToken,
): Promise<ProviderReferralItem> {
  const normalizedDecision =
    decision === "accept" || decision === "provider_accepted" ? "accept" : "reject";
  const response = await authorizedFetch(`/provider/referrals/${id}/respond`, getAccessToken, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision: normalizedDecision, note: noteText }),
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, "Unable to respond to referral"));
  }
  return response.json();
}

export type DemoScript = {
  id: string;
  title: string;
  description: string;
  user_messages: string[];
};

export async function fetchDemoScript(): Promise<DemoScript> {
  const response = await fetch(`${API_BASE}/demo/script`);
  if (!response.ok) {
    throw new Error("Failed to load demo script");
  }
  return response.json();
}
