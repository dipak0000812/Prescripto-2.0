import {
  lazy,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import type { FormEvent, KeyboardEvent } from "react";

import {
  checkContactVerification,
  confirmReferral,
  createSession,
  fetchDemoScript,
  getFamilyCareRequests,
  getSession,
  intakeFieldLabel,
  saveFamilyProfile,
  selectProvider,
  startContactVerification,
  sendMessageStream,
  withdrawFamilyCareRequest,
} from "./api";
import type {
  FamilyCareRequestItem,
  MatchResult,
  ResumedSession,
  SessionDetail,
  SessionMessage,
} from "./api";
import {
  enqueueSpeech,
  isSpeechSupported,
  prepareSpeechVoices,
  resetSpeechQueue,
  stopSpeech,
  waitForSpeechToFinish,
} from "./speech";
import { abortListening, isMicSupported, listenForSpeech, requestMicAccess } from "./mic";
import { contactPhoneConfigured, contactPhoneDisplay, contactPhoneTelUri } from "./contact";
import { isPublicDemoMode } from "./demoMode";
import LandingPage from "./LandingPage";
import NotificationBell from "./NotificationBell";
import { useAuthSession } from "./authContext";
import "./App.css";

const ProviderOnboardingPage = lazy(() =>
  import("./PortalPages").then((module) => ({ default: module.ProviderOnboardingPage })),
);
const StaffPortalPage = lazy(() =>
  import("./PortalPages").then((module) => ({ default: module.StaffPortalPage })),
);
const PatientDashboardPage = lazy(() =>
  import("./PortalPages").then((module) => ({ default: module.PatientDashboardPage })),
);
const AdminDashboardPage = lazy(() =>
  import("./PortalPages").then((module) => ({ default: module.AdminDashboardPage })),
);
const LegalPages = lazy(() => import("./LegalPages"));

type PortalPage = "provider" | "staff" | "care" | "patient" | "admin" | null;
const REQUIRED_INTAKE_FIELDS = [
  "caller.name",
  "caller.phone",
  "caller.relationship_to_care_recipient",
  "care_recipient.age",
  "location_preferences.postal_code",
  "care_needs",
  "timing.urgency",
  "financial.monthly_budget_max",
  "consent.consent_to_contact",
] as const;

const ALL_REQUIRED_FIELDS = [...REQUIRED_INTAKE_FIELDS];

function getInitialPortalPage(): Exclude<PortalPage, "care" | null> | null {
  const portal = new URLSearchParams(window.location.search).get("portal");
  return portal === "provider" || portal === "staff" || portal === "patient" || portal === "admin"
    ? portal
    : null;
}

function shouldShowLandingPage(): boolean {
  const params = new URLSearchParams(window.location.search);
  return (
    getInitialPortalPage() === null
    && params.get("workspace") !== "care"
  );
}

function defaultPortalForAuth(auth: {
  roles: string[];
  permissions: string[];
}): Exclude<PortalPage, "care"> {
  if (auth.permissions.includes("view:admin_dashboard")) {
    return "admin";
  }
  if (auth.permissions.includes("read:operator")) {
    return "staff";
  }
  if (auth.roles.includes("provider_applicant") || auth.roles.includes("provider")) {
    return "provider";
  }
  if (auth.roles.includes("patient")) {
    return "patient";
  }
  return null;
}

function canAccessPortal(
  portal: Exclude<PortalPage, "care" | null>,
  auth: { roles: string[]; permissions: string[] },
): boolean {
  if (portal === "admin") {
    return auth.permissions.includes("view:admin_dashboard");
  }
  if (portal === "staff") {
    return auth.permissions.includes("read:operator");
  }
  if (portal === "provider") {
    return auth.roles.includes("provider_applicant") || auth.roles.includes("provider");
  }
  return auth.roles.includes("patient");
}

function App() {
  const auth = useAuthSession();
  const [portalPage, setPortalPage] = useState<Exclude<PortalPage, "care">>(
    getInitialPortalPage,
  );
  const [showLanding, setShowLanding] = useState(shouldShowLandingPage);
  const [autoRouted, setAutoRouted] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<SessionMessage[]>([]);
  const [matches, setMatches] = useState<MatchResult[]>([]);
  const [careRecommendation, setCareRecommendation] = useState<SessionDetail["care_recommendation"]>();
  const [completionPercent, setCompletionPercent] = useState(0);
  const [missingFields, setMissingFields] = useState<string[]>(ALL_REQUIRED_FIELDS);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [micEnabled, setMicEnabled] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [referralStatus, setReferralStatus] = useState<string | null>(null);
  const [referralReferenceId, setReferralReferenceId] = useState<string | null>(null);
  const [familyRequests, setFamilyRequests] = useState<FamilyCareRequestItem[]>([]);
  const [familyRequestsLoading, setFamilyRequestsLoading] = useState(false);
  const [familyRequestsError, setFamilyRequestsError] = useState<string | null>(null);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [contactVerified, setContactVerified] = useState(false);
  const [verificationSent, setVerificationSent] = useState(false);
  const [verificationCode, setVerificationCode] = useState("");
  const [shareConsent, setShareConsent] = useState(false);
  const [saveProfileForFuture, setSaveProfileForFuture] = useState(false);
  const [savedProfileExpiry, setSavedProfileExpiry] = useState<string | null>(null);
  const [demoRunning, setDemoRunning] = useState(false);
  const [liveUserTranscript, setLiveUserTranscript] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const micEnabledRef = useRef(false);
  const runDemoOnWorkspaceOpenRef = useRef(false);
  const wasAuthenticatedRef = useRef(false);

  const speechSupported = useMemo(() => isSpeechSupported(), []);
  const micSupported = useMemo(() => isMicSupported(), []);
  const publicDemo = useMemo(() => isPublicDemoMode(), []);
  const simulatedReferral = publicDemo || referralStatus === "mock_complete";
  const requireFamilyAuth = import.meta.env.PROD && !publicDemo;
  const requirePhoneVerification = import.meta.env.PROD && !publicDemo;

  useEffect(() => {
    micEnabledRef.current = micEnabled;
  }, [micEnabled]);

  useEffect(() => {
    if (!auth.authenticated) {
      if (wasAuthenticatedRef.current) {
        wasAuthenticatedRef.current = false;
        updateAppRoute(null);
        setPortalPage(null);
        setShowLanding(true);
      }
      setAutoRouted(false);
      return;
    }
    wasAuthenticatedRef.current = true;
    if (auth.accountLoading || autoRouted) {
      return;
    }
    const portal = getInitialPortalPage();
    const workspace = new URLSearchParams(window.location.search).get("workspace");
    if (portal) {
      if (canAccessPortal(portal, auth)) {
        setPortalPage(portal);
        setShowLanding(false);
        setAutoRouted(true);
        return;
      }
      const fallbackPortal = defaultPortalForAuth(auth);
      if (fallbackPortal) {
        updateAppRoute(fallbackPortal);
        setPortalPage(fallbackPortal);
        setShowLanding(false);
        setAutoRouted(true);
        return;
      }
    } else if (workspace === "care") {
      setPortalPage(null);
      setShowLanding(false);
      setAutoRouted(true);
    } else if (window.location.pathname === "/" || window.location.pathname === "/index.html") {
      const defaultPortal = defaultPortalForAuth(auth);
      if (defaultPortal) {
        updateAppRoute(defaultPortal);
        setPortalPage(defaultPortal);
        setShowLanding(false);
      }
      setAutoRouted(true);
    }
  }, [
    auth,
    auth.accountLoading,
    auth.authenticated,
    auth.permissions,
    auth.roles,
    autoRouted,
  ]);

  useEffect(() => {
    if (showLanding || portalPage !== null) {
      return;
    }
    if (runDemoOnWorkspaceOpenRef.current) {
      runDemoOnWorkspaceOpenRef.current = false;
      return;
    }
    if (!sessionId) {
      void bootstrapSession();
    }
  }, [portalPage, showLanding, sessionId]);

  useEffect(() => {
    if (
      !auth.authenticated ||
      auth.accountLoading ||
      !auth.roles.includes("patient") ||
      publicDemo
    ) {
      setFamilyRequests([]);
      setFamilyRequestsError(null);
      return;
    }
    let active = true;
    setFamilyRequestsLoading(true);
    setFamilyRequestsError(null);
    void getFamilyCareRequests(auth.getAccessToken)
      .then((requests) => {
        if (active) {
          setFamilyRequests(requests);
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setFamilyRequestsError(
            cause instanceof Error ? cause.message : "Unable to load your care requests",
          );
        }
      })
      .finally(() => {
        if (active) {
          setFamilyRequestsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [
    auth.accountLoading,
    auth.authenticated,
    auth.getAccessToken,
    auth.roles,
    publicDemo,
    referralReferenceId,
    referralStatus,
  ]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, matches, liveUserTranscript]);

  async function bootstrapSession() {
    setLoading(true);
    setError(null);
    try {
      const session = await createSession();
      setSessionId(session.session_id);
      setMessages([{ role: "assistant", content: session.greeting }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start session");
    } finally {
      setLoading(false);
    }
  }

  async function refreshSession(id: string, preserveMessages = false) {
    const detail = await getSession(id);
    if (!preserveMessages) {
      setMessages(detail.messages);
    }
    setMatches(detail.matches);
    setCareRecommendation(detail.care_recommendation);
    setCompletionPercent(detail.completion_percent);
    setMissingFields(
      detail.completion_percent === 0 && detail.missing_fields.length === 0
        ? ALL_REQUIRED_FIELDS
        : detail.missing_fields,
    );
    setReferralStatus(detail.referral?.status ?? null);
    setReferralReferenceId(detail.referral?.reference_id ?? null);
    setSelectedProviderId(detail.referral?.provider_id ?? null);
    setContactVerified(detail.contact_verified);
  }

  async function sendUserMessage(
    content: string,
    options?: { speakUserFirst?: boolean; speakAssistant?: boolean },
    activeSessionId = sessionId,
  ) {
    if (!activeSessionId) {
      return;
    }
    const shouldSpeakUser = options?.speakUserFirst === true;
    const shouldSpeakAssistant = options?.speakAssistant ?? voiceEnabled;
    setLiveUserTranscript(null);
    if (shouldSpeakUser) {
      await enqueueSpeech("user", content);
    }
    setMessages((current) => [...current, { role: "user", content }]);
    setMessages((current) => [...current, { role: "assistant", content: "" }]);
    try {
      const reply = await sendMessageStream(activeSessionId, content, (token) => {
        setMessages((current) => {
          const next = [...current];
          const last = next[next.length - 1];
          if (last?.role === "assistant") {
            next[next.length - 1] = { ...last, content: last.content + token };
          }
          return next;
        });
      });
      setMatches(reply.matches ?? []);
      setCareRecommendation(reply.care_recommendation);
      const storageConsentPending =
        reply.state === "DISCLOSURE_AND_CONSENT"
        && reply.intake.consent?.consent_to_store_information !== true;
      await refreshSession(activeSessionId, storageConsentPending);
      if (shouldSpeakAssistant) {
        abortListening();
        await enqueueSpeech("assistant", reply.content);
      }
      if (micEnabledRef.current && !demoRunning) {
        void scheduleMicListen(shouldSpeakAssistant ? 250 : 0);
      }
    } catch (err) {
      setMessages((current) => {
        const next = [...current];
        if (next.at(-1)?.role === "assistant" && !next.at(-1)?.content) {
          next.pop();
        }
        if (next.at(-1)?.role === "user" && next.at(-1)?.content === content) {
          next.pop();
        }
        return next;
      });
      setInput(content);
      throw err;
    }
  }

  async function scheduleMicListen(delayMs = 0) {
    if (!micEnabledRef.current || demoRunning) {
      return;
    }
    window.setTimeout(() => {
      void maybeAutoListen();
    }, delayMs);
  }

  async function maybeAutoListen() {
    if (!micEnabledRef.current || !sessionId || loading || demoRunning || listening) {
      return;
    }
    setListening(true);
    setError(null);
    setLiveUserTranscript("");
    let sentMessage = false;
    try {
      await waitForSpeechToFinish();
      if (!micEnabledRef.current || demoRunning) {
        return;
      }
      const transcript = await listenForSpeech({
        onTranscript: (text) => {
          setLiveUserTranscript(text);
        },
      });
      if (!transcript.trim() || !micEnabledRef.current || demoRunning) {
        return;
      }
      sentMessage = true;
      setLoading(true);
      await sendUserMessage(transcript);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Microphone input failed");
    } finally {
      setListening(false);
      setLoading(false);
      if (!sentMessage) {
        setLiveUserTranscript(null);
      }
      if (!sentMessage && micEnabledRef.current && !demoRunning) {
        void scheduleMicListen(400);
      }
    }
  }

  async function handleEnableVoice() {
    if (!speechSupported) {
      setError("Speech is not supported in this browser");
      return;
    }
    setError(null);
    await prepareSpeechVoices();
    setVoiceEnabled(true);
    const latestAssistant = [...messages].reverse().find((message) => message.role === "assistant");
    if (latestAssistant?.content.trim()) {
      await enqueueSpeech("assistant", latestAssistant.content);
    }
  }

  function handleDisableVoice() {
    stopSpeech();
    resetSpeechQueue();
    setVoiceEnabled(false);
  }

  async function handleEnableMic() {
    if (!micSupported) {
      setError("Microphone input is not supported in this browser");
      return;
    }
    setError(null);
    try {
      await requestMicAccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to access the microphone");
      micEnabledRef.current = false;
      setMicEnabled(false);
      return;
    }
    micEnabledRef.current = true;
    setMicEnabled(true);
    await waitForSpeechToFinish();
    void scheduleMicListen(200);
  }

  function handleDisableMic() {
    micEnabledRef.current = false;
    setMicEnabled(false);
    setListening(false);
    setLiveUserTranscript(null);
    abortListening();
  }

  async function handleMicToggle() {
    if (micEnabledRef.current) {
      handleDisableMic();
      return;
    }
    await handleEnableMic();
  }

  async function submitComposerMessage() {
    if (!sessionId || !input.trim() || loading || demoRunning) {
      return;
    }
    const content = input.trim();
    setInput("");
    setLoading(true);
    setError(null);
    try {
      await sendUserMessage(content);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to send message");
    } finally {
      setLoading(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    await submitComposerMessage();
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) {
      return;
    }
    event.preventDefault();
    void submitComposerMessage();
  }

  async function handleRunDemo() {
    if (loading || demoRunning) {
      return;
    }
    setDemoRunning(true);
    setLoading(true);
    setError(null);
    setMatches([]);
    setCareRecommendation(undefined);
    setReferralStatus(null);
    setReferralReferenceId(null);
    setSelectedProviderId(null);
    setContactVerified(false);
    setVerificationSent(false);
    setVerificationCode("");
    setShareConsent(false);
    setMissingFields(ALL_REQUIRED_FIELDS);
    setCompletionPercent(0);
    resetSpeechQueue();
    try {
      const useVoice = voiceEnabled;
      if (useVoice) {
        await prepareSpeechVoices();
        if (!voiceEnabled) {
          setVoiceEnabled(true);
        }
      }
      const script = await fetchDemoScript();
      const session = await createSession();
      setSessionId(session.session_id);
      setMessages([{ role: "assistant", content: session.greeting }]);
      if (useVoice) {
        await enqueueSpeech("assistant", session.greeting);
      }
      for (const message of script.user_messages) {
        await new Promise((resolve) => window.setTimeout(resolve, 400));
        await sendUserMessage(
          message,
          { speakUserFirst: useVoice, speakAssistant: useVoice },
          session.session_id,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo walkthrough failed");
    } finally {
      setLoading(false);
      setDemoRunning(false);
    }
  }

  async function handleSelectProvider(providerId: string) {
    if (!sessionId) {
      return;
    }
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

  async function handleSendVerificationCode() {
    if (!sessionId) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await startContactVerification(sessionId);
      setVerificationSent(result.sent);
      setContactVerified(result.verified);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to send a verification code");
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyContact() {
    if (!sessionId || !verificationCode.trim()) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await checkContactVerification(sessionId, verificationCode.trim());
      setContactVerified(result.verified);
      if (!result.verified) {
        setError(`That code was not accepted. ${result.attempts_remaining ?? 0} attempts remain.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to verify the phone number");
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmReferral(sendDirectly: boolean) {
    if (!sessionId || !selectedProviderId || !shareConsent) {
      return;
    }
    if (requireFamilyAuth && !auth.authenticated) {
      setError(
        auth.configured
          ? "Sign in before submitting a care request."
          : "Authentication is not configured, so a care request cannot be submitted.",
      );
      return;
    }
    if (requirePhoneVerification && !contactVerified) {
      setError("Verify your contact number before submitting the referral.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const referral = await confirmReferral(
        sessionId,
        true,
        auth.authenticated ? auth.getAccessToken : undefined,
        !auth.authenticated,
        sendDirectly,
      );
      setReferralStatus(referral.status);
      setReferralReferenceId(referral.reference_id);
      await refreshSession(sessionId);
      // Provide feedback based on status
      if (referral.status === "pending_operator_review") {
        setError(
          "Your request has been received by the Zenkai care team. A care navigator will review it and coordinate with the selected provider."
        );
      } else if (referral.status === "pending_provider_response") {
        setError(
          "Your consented request has been sent to the selected provider's dashboard. You will be notified when they respond."
        );
      } else if (referral.status === "mock_complete") {
        setError(
          "Your referral request has been recorded (demo mode). No real provider was contacted."
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to submit referral");
    } finally {
      setLoading(false);
    }
  }

  async function handleFamilySignIn() {
    await handlePatientAuthentication(false);
  }

  async function handlePatientAuthentication(signUp: boolean) {
    setError(null);
    try {
      await auth.login({
        role: "patient",
        screenHint: signUp ? "signup" : undefined,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in");
    }
  }

  async function handleRefreshReferralStatus() {
    if (!sessionId) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const detail = await getSession(sessionId);
      setReferralStatus(detail.referral?.status ?? null);
      setReferralReferenceId(detail.referral?.reference_id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to refresh referral status");
    } finally {
      setLoading(false);
    }
  }

  async function handleRefreshFamilyRequests() {
    setFamilyRequestsLoading(true);
    setFamilyRequestsError(null);
    try {
      setFamilyRequests(await getFamilyCareRequests(auth.getAccessToken));
    } catch (err) {
      setFamilyRequestsError(
        err instanceof Error ? err.message : "Unable to refresh your care requests",
      );
    } finally {
      setFamilyRequestsLoading(false);
    }
  }

  async function handleWithdrawFamilyRequest(request: FamilyCareRequestItem) {
    if (!window.confirm(`Withdraw request ${request.reference_id}?`)) {
      return;
    }
    setFamilyRequestsLoading(true);
    setFamilyRequestsError(null);
    try {
      const updated = await withdrawFamilyCareRequest(
        request.reference_id,
        auth.getAccessToken,
      );
      setFamilyRequests((current) =>
        current.map((item) =>
          item.reference_id === updated.reference_id ? updated : item,
        ),
      );
      if (request.reference_id === referralReferenceId) {
        setReferralStatus(updated.status);
      }
    } catch (err) {
      setFamilyRequestsError(
        err instanceof Error ? err.message : "Unable to withdraw this care request",
      );
    } finally {
      setFamilyRequestsLoading(false);
    }
  }

  async function handleSaveFamilyProfile() {
    if (!sessionId || !saveProfileForFuture || !contactVerified) {
      setError("Choose to save the profile and verify your mobile number first.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const savedProfile = await saveFamilyProfile(sessionId);
      setSavedProfileExpiry(savedProfile.expires_at);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save this care profile");
    } finally {
      setLoading(false);
    }
  }

  async function startVoiceInput() {
    if (!micSupported) {
      setError("Microphone input is not supported in this browser");
      return;
    }
    setError(null);
    try {
      await requestMicAccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to access the microphone");
      return;
    }
    setListening(true);
    setLiveUserTranscript("");
    try {
      const transcript = await listenForSpeech({
        onTranscript: (text) => {
          setLiveUserTranscript(text);
        },
      });
      if (transcript) {
        setInput(transcript);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Microphone input failed");
    } finally {
      setListening(false);
      setLiveUserTranscript(null);
    }
  }

  function speak(text: string) {
    if (!speechSupported) {
      return;
    }
    void enqueueSpeech("assistant", text);
  }

  function openCareWorkspace() {
    updateAppRoute("care");
    setPortalPage(null);
    setShowLanding(false);
  }

  function openProviderPortal() {
    updateAppRoute("provider");
    setPortalPage("provider");
    setShowLanding(false);
  }

  function openStaffPortal() {
    updateAppRoute("staff");
    setPortalPage("staff");
    setShowLanding(false);
  }

  function openPatientDashboard() {
    updateAppRoute("patient");
    setPortalPage("patient");
    setShowLanding(false);
  }

  function openAdminDashboard() {
    updateAppRoute("admin");
    setPortalPage("admin");
    setShowLanding(false);
  }

  function openDemoWorkspace() {
    runDemoOnWorkspaceOpenRef.current = true;
    updateAppRoute(null);
    setPortalPage(null);
    setShowLanding(false);
    void handleRunDemo();
  }

  function resumeFamilySession(session: ResumedSession) {
    updateAppRoute("care");
    setPortalPage(null);
    setSessionId(session.session_id);
    setMessages([{ role: "assistant", content: session.greeting }]);
    setMatches([]);
    setCareRecommendation(undefined);
    setCompletionPercent(0);
    setMissingFields(ALL_REQUIRED_FIELDS);
    setReferralStatus(null);
    setReferralReferenceId(null);
    setSelectedProviderId(null);
    setContactVerified(false);
    setVerificationSent(false);
    setVerificationCode("");
    setShareConsent(false);
    setSaveProfileForFuture(false);
    setSavedProfileExpiry(null);
    setShowLanding(false);
    setLoading(true);
    setError(null);
    void refreshSession(session.session_id)
      .catch((cause) => {
        setError(cause instanceof Error ? cause.message : "Unable to load the resumed profile");
      })
      .finally(() => setLoading(false));
  }

  function returnHome() {
    handleDisableMic();
    stopSpeech();
    updateAppRoute(null);
    setPortalPage(null);
    setShowLanding(true);
  }

  function updateAppRoute(route: PortalPage) {
    const url = new URL(window.location.href);
    url.searchParams.delete("portal");
    url.searchParams.delete("workspace");
    if (route === "provider" || route === "staff" || route === "patient" || route === "admin") {
      url.searchParams.set("portal", route);
    } else if (route === "care") {
      url.searchParams.set("workspace", route);
    }
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }

  if (["/privacy", "/terms", "/contact"].includes(window.location.pathname)) {
    return (
      <Suspense fallback={<p role="status">Loading page…</p>}>
        <LegalPages />
      </Suspense>
    );
  }

  if (portalPage === "provider") {
    return (
      <Suspense fallback={<p role="status">Loading provider dashboard…</p>}>
        <ProviderOnboardingPage onBack={returnHome} />
      </Suspense>
    );
  }

  if (portalPage === "staff") {
    return (
      <Suspense fallback={<p role="status">Loading staff dashboard…</p>}>
        <StaffPortalPage onBack={returnHome} />
      </Suspense>
    );
  }

  if (portalPage === "patient") {
    return (
      <Suspense fallback={<p role="status">Loading patient dashboard…</p>}>
        <PatientDashboardPage onBack={returnHome} />
      </Suspense>
    );
  }

  if (portalPage === "admin") {
    return (
      <Suspense fallback={<p role="status">Loading admin dashboard…</p>}>
        <AdminDashboardPage onBack={returnHome} />
      </Suspense>
    );
  }

  if (showLanding) {
    return (
      <LandingPage
        onStartCare={openCareWorkspace}
        onRunDemo={openDemoWorkspace}
        onProviderApply={openProviderPortal}
        onStaffPortal={openStaffPortal}
        onPatientDashboard={openPatientDashboard}
        onAdminDashboard={openAdminDashboard}
        onPatientAuthentication={(signUp) => void handlePatientAuthentication(signUp)}
        onResumeSession={resumeFamilySession}
        allowProfileResume={!publicDemo}
        showStaffPortal={
          auth.permissions.includes("read:operator") ||
          auth.permissions.includes("manage:providers") ||
          auth.permissions.includes("manage:referrals")
        }
        showPatientDashboard={auth.roles.includes("patient")}
        showProviderDashboard={
          auth.roles.includes("provider_applicant") || auth.roles.includes("provider")
        }
        showAdminDashboard={auth.permissions.includes("view:admin_dashboard")}
        showSignOut={auth.authenticated}
        authLoading={auth.loading}
        accountError={auth.accountError}
        userName={auth.userName}
        onLogout={auth.logout}
      />
    );
  }

  return (
    <div className="app-shell">
      <div className="workspace-topbar">
        <button type="button" onClick={returnHome}>
          <span aria-hidden="true">←</span> Back to Home
        </button>
        <span>ZENKAI <i /> CARE NAVIGATOR</span>
        <NotificationBell />
        {auth.authenticated ? (
          <div className="workspace-account">
            <span>{auth.userName}</span>
            <button type="button" onClick={auth.logout}>Sign out</button>
          </div>
        ) : null}
      </div>
      <header className="site-header">
        <div className="site-header-main">
          <div className="brand-lockup">
            <div className="brand-mark" aria-hidden="true">
              Z
            </div>
            <div className="brand-copy">
              <p className="brand-eyebrow">Elder-care navigation · India</p>
              <h1 className="brand-title">Zenkai</h1>
              <p className="brand-lead">
                A compassionate guide for Indian families exploring elder-care options — by text or voice.
              </p>
              {!publicDemo && contactPhoneConfigured() ? (
                <p className="contact-phone">
                  Call Zenkai{" "}
                  <a href={contactPhoneTelUri()}>{contactPhoneDisplay()}</a>
                </p>
              ) : null}
            </div>
          </div>

          <div className="header-panel">
            <div className="progress-meter">
              <div
                className="progress-ring"
                style={{ "--progress": `${completionPercent}%` } as CSSProperties}
                aria-hidden="true"
              >
                <span>{completionPercent}%</span>
              </div>
              <div className="progress-copy">
                <span className="progress-label">Intake progress</span>
                <strong>{completionPercent === 100 ? "Complete" : "In progress"}</strong>
              </div>
            </div>

            <div className="header-actions">
              {speechSupported ? (
                <button
                  type="button"
                  className={`header-pill${voiceEnabled ? " is-active" : ""}`}
                  title={voiceEnabled ? "Zenkai reads replies aloud" : "Enable Zenkai voice output"}
                  onClick={voiceEnabled ? handleDisableVoice : () => void handleEnableVoice()}
                  disabled={!voiceEnabled && (loading || demoRunning)}
                >
                  {voiceEnabled ? "Voice on" : "Voice"}
                </button>
              ) : null}
              {micSupported ? (
                <button
                  type="button"
                  className={`header-pill${micEnabled ? " is-active" : ""}`}
                  title={micEnabled ? "Turn off microphone input" : "Enable microphone input"}
                  aria-pressed={micEnabled}
                  onClick={() => void handleMicToggle()}
                  disabled={loading || demoRunning}
                >
                  {micEnabled ? "Mic on" : "Mic"}
                </button>
              ) : null}
              <button
                type="button"
                className="header-pill header-pill-primary"
                title="Replay the Pune post-stroke demo scenario"
                disabled={loading || demoRunning}
                onClick={() => void handleRunDemo()}
              >
                {demoRunning ? "Demo…" : "Run demo"}
              </button>
            </div>
          </div>
        </div>
      </header>

      {publicDemo ? (
        <div className="demo-banner" role="note">
          <strong>Demonstration only.</strong> Zenkai is a student project—not medical advice,
          diagnosis, or emergency services. In an emergency call 112 (or 108 for an ambulance).
          Providers shown are fictional sample data; please do not enter real personal or medical
          information. Demo messages may be processed by the configured hosted AI provider.
          Referrals and follow-up actions are <strong>simulated</strong>. Project
          lineage and rights information is documented in ATTRIBUTION.md.
        </div>
      ) : null}
      {!publicDemo ? (
        <details className="privacy-disclosure">
          <summary>How Zenkai handles your information</summary>
          <p>
            Care details are processed by Ollama on this private server and stored in the server's
            PostgreSQL database. Authorized Zenkai staff may access the session to coordinate care. Sessions
            without an open referral are deleted after the configured retention period; an open
            referral is retained until it is closed. Twilio receives your mobile number and
            verification code only for SMS phone verification, not your care history. After you
            select a provider, verify your phone, and give explicit referral-sharing consent, you
            can send the request to that provider's dashboard or ask a Zenkai care navigator to
            coordinate it instead.
            This service is not emergency care; call 112 or 108 in an emergency.
          </p>
        </details>
      ) : null}

      <main className="layout">
        <section className="chat-panel">
          <div className="messages">
            {messages.map((message, index) => (
              <article key={`${message.role}-${index}`} className={`message ${message.role}`}>
                <span>{message.role === "assistant" ? "Zenkai" : "Caller"}</span>
                <p>{message.content}</p>
                {message.role === "assistant" && message.content && voiceEnabled ? (
                  <button type="button" className="ghost-button" onClick={() => speak(message.content)}>
                    Replay
                  </button>
                ) : null}
              </article>
            ))}
            {liveUserTranscript !== null ? (
              <article className="message user is-live">
                <span>Caller</span>
                <p>{liveUserTranscript || "Listening…"}</p>
              </article>
            ) : null}
            <div ref={messagesEndRef} />
          </div>

          <form className="composer" onSubmit={handleSubmit}>
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder="Describe the care situation or answer Zenkai's question..."
              rows={3}
            />
            <div className="composer-actions">
              <button type="submit" disabled={loading || demoRunning || !input.trim()}>
                {loading ? "Sending..." : "Send"}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={loading || demoRunning || !micSupported}
                onClick={() => {
                  if (listening) {
                    if (micEnabledRef.current) {
                      handleDisableMic();
                    } else {
                      abortListening();
                    }
                  } else {
                    void startVoiceInput();
                  }
                }}
              >
                {listening ? "Stop listening" : micEnabled ? "Speak now" : "Use mic"}
              </button>
            </div>
          </form>
          {error ? (
            <p className="error">{error}</p>
          ) : !micSupported ? (
            <p className="error">
              Microphone input is not supported in this browser. You can continue by typing.
            </p>
          ) : null}
        </section>

        <aside className="side-panel">
          <section className="info-card intake-card">
            <h2>Intake checklist</h2>
            <ul className="intake-checklist">
              {REQUIRED_INTAKE_FIELDS.map((field) => {
                const complete =
                  completionPercent > 0 ? !missingFields.includes(field) : false;
                return (
                  <li key={field} className={complete ? "complete" : "pending"}>
                    <span>{complete ? "✓" : "○"}</span>
                    {intakeFieldLabel(field)}
                  </li>
                );
              })}
            </ul>
          </section>

          {careRecommendation ? (
            <section className="info-card">
              <h2>Care recommendation</h2>
              <p className="pill">{careRecommendation.primary.replaceAll("_", " ")}</p>
              <p>{careRecommendation.rationale}</p>
            </section>
          ) : null}

          {matches.length > 0 ? (
            <section className="info-card">
              <h2>Provider matches</h2>
              {publicDemo ? (
                <p className="demo-simulation-note">
                  Selecting a provider records a <strong>simulated</strong> referral for demo
                  purposes only—no real provider is contacted.
                </p>
              ) : null}
              <div className="provider-list">
                {matches.map((match) => (
                  <article key={match.provider_id} className="provider-card">
                    <div className="provider-card-header">
                      <strong>{match.provider_name}</strong>
                      <span className={`listing-status listing-${match.verification_status}`}>
                        {match.verification_status === "verified"
                          ? "Verified listing"
                          : match.verification_status === "demo"
                            ? "Synthetic sample · not verified"
                            : "Unverified listing"}
                      </span>
                    </div>
                    <p className="provider-location">
                      {match.provider_type.replaceAll("_", " ")} · {match.city}, {match.state} {match.postal_code}
                    </p>
                    <p className="provider-pricing">
                      ₹{match.monthly_min.toLocaleString("en-IN")}–₹{match.monthly_max.toLocaleString("en-IN")} / month
                    </p>
                    <p className="provider-languages">Languages: {match.languages.join(", ")}</p>
                    <ul>
                      {match.strengths.slice(0, 3).map((strength) => (
                        <li key={strength}>{strength}</li>
                      ))}
                    </ul>
                    {match.concerns.length > 0 ? (
                      <p className="provider-caveat">{match.concerns.slice(0, 2).join(" · ")}</p>
                    ) : null}
                    {match.contact_email ? (
                      <p>
                        <a
                          href={`mailto:${match.contact_email}?subject=${encodeURIComponent(
                            `Care inquiry for ${match.provider_name}`,
                          )}`}
                        >
                          Email this provider directly
                        </a>
                      </p>
                    ) : null}
                    <button
                      type="button"
                      disabled={loading || Boolean(referralStatus)}
                      onClick={() => void handleSelectProvider(match.provider_id)}
                    >
                      {selectedProviderId === match.provider_id ? "Selected" : "Choose this provider"}
                    </button>
                  </article>
                ))}
              </div>
            </section>
          ) : null}

          {careRecommendation && matches.length === 0 ? (
            <section className="info-card">
              <h2>Provider matches</h2>
              <p>
                No current provider listings matched these details. You can review your care
                preferences or try again with a different location or budget. This does not mean
                that care is unavailable.
              </p>
            </section>
          ) : null}

          {matches.length > 0 && !publicDemo ? (
            <section className="info-card saved-profile-card">
              <h2>Save your care profile?</h2>
              {savedProfileExpiry ? (
                <p className="verified-hint">
                  Saved until {new Date(savedProfileExpiry).toLocaleDateString("en-IN")}. You can
                  delete it later after phone verification.
                </p>
              ) : (
                <>
                  <label className="share-consent">
                    <input
                      type="checkbox"
                      checked={saveProfileForFuture}
                      onChange={(event) => setSaveProfileForFuture(event.target.checked)}
                    />
                    <span>
                      Optional: securely save the matching details for 90 days so I can resume next
                      time. Saving again replaces the previous saved profile for this number. This
                      does not authorize provider sharing.
                    </span>
                  </label>
                  {saveProfileForFuture && !contactVerified && (
                    !selectedProviderId
                    || (referralStatus && referralStatus !== "awaiting_confirmation")
                  ) ? (
                    <div className="contact-verification">
                      <h3>Verify your mobile number to save</h3>
                      {!verificationSent ? (
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void handleSendVerificationCode()}
                        >
                          Send SMS verification code
                        </button>
                      ) : (
                        <>
                          <label>
                            SMS verification code
                            <input
                              aria-label="SMS verification code"
                              inputMode="numeric"
                              autoComplete="one-time-code"
                              maxLength={10}
                              value={verificationCode}
                              onChange={(event) => setVerificationCode(event.target.value)}
                            />
                          </label>
                          <button
                            type="button"
                            disabled={loading || !verificationCode.trim()}
                            onClick={() => void handleVerifyContact()}
                          >
                            Verify number
                          </button>
                        </>
                      )}
                    </div>
                  ) : null}
                  {saveProfileForFuture ? (
                    <button
                      type="button"
                      disabled={loading || !contactVerified}
                      onClick={() => void handleSaveFamilyProfile()}
                    >
                      Save profile for 90 days
                    </button>
                  ) : null}
                </>
              )}
            </section>
          ) : null}

          {selectedProviderId && (!referralStatus || referralStatus === "awaiting_confirmation") ? (
            <section className="info-card referral-consent-card">
              <p className="portal-kicker">YOUR CHOICE · YOUR CONSENT</p>
              <h2>Request care from your selected provider</h2>
              <p>
                {publicDemo
                  ? "Demo only: recording this choice does not contact real staff or a provider."
                  : "Your request goes to the selected provider's dashboard only after you confirm below. You can instead ask the Zenkai care team to coordinate it."}
              </p>
              {!contactVerified && (requirePhoneVerification || saveProfileForFuture) ? (
                <div className="contact-verification">
                  <h3>Verify your contact number</h3>
                  {!verificationSent ? (
                    <button type="button" disabled={loading} onClick={() => void handleSendVerificationCode()}>
                      Send SMS verification code
                    </button>
                  ) : (
                    <>
                      <p>Enter the code sent to your mobile number.</p>
                      <div className="verification-code-row">
                        <input
                          aria-label="SMS verification code"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          maxLength={10}
                          value={verificationCode}
                          onChange={(event) => setVerificationCode(event.target.value)}
                        />
                        <button
                          type="button"
                          disabled={loading || !verificationCode.trim()}
                          onClick={() => void handleVerifyContact()}
                        >
                          Verify number
                        </button>
                      </div>
                    </>
                  )}
                </div>
              ) : null}
              {contactVerified ? <p className="verified-hint">✓ Contact number verified</p> : null}
              {(requireFamilyAuth || (selectedProviderId && matches.find((m) => m.provider_id === selectedProviderId)?.verification_status === "verified" && !publicDemo)) && !auth.authenticated ? (
                <div className="contact-verification">
                  <h3>Sign in to submit this request</h3>
                  <p>
                    Your request will be associated with your Zenkai account so you can access or
                    withdraw it later and send it directly to the verified provider&apos;s dashboard.
                  </p>
                  {auth.loading ? (
                    <p role="status">Checking your secure sign-in session…</p>
                  ) : auth.configured ? (
                    <div className="contact-verification-actions">
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void handleFamilySignIn()}
                      >
                        Log in securely
                      </button>
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void handlePatientAuthentication(true)}
                      >
                        Create patient account
                      </button>
                    </div>
                  ) : (
                    <p>Authentication is not configured. You can continue exploring, but cannot submit a request.</p>
                  )}
                </div>
              ) : null}
              {!requirePhoneVerification && !publicDemo ? (
                <p className="local-verification-note">
                  Local development only: phone verification is enforced in production.
                </p>
              ) : null}
              <label className="share-consent">
                <input
                  type="checkbox"
                  checked={shareConsent}
                  onChange={(event) => setShareConsent(event.target.checked)}
                />
                <span>
                  I consent to Zenkai sharing the relevant care summary and my contact details with
                  this selected provider for referral coordination.
                </span>
              </label>
              <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                <button
                  type="button"
                  disabled={
                    loading
                    || !shareConsent
                    || (requirePhoneVerification && !contactVerified)
                    || (saveProfileForFuture && !contactVerified)
                    || (requireFamilyAuth && !auth.authenticated)
                  }
                  onClick={() => void handleConfirmReferral(true)}
                >
                  {publicDemo ? "Record simulated referral" : "Send consented request to provider"}
                </button>
                {!publicDemo ? (
                  <button
                    type="button"
                    className="secondary"
                    disabled={
                      loading
                      || !shareConsent
                      || (requirePhoneVerification && !contactVerified)
                      || (requireFamilyAuth && !auth.authenticated)
                    }
                    onClick={() => void handleConfirmReferral(false)}
                  >
                    Ask Zenkai to coordinate this referral
                  </button>
                ) : null}
              </div>
            </section>
          ) : null}

          {referralStatus && referralStatus !== "awaiting_confirmation" ? (
            <section className="info-card success">
              <h2>{simulatedReferral ? "Simulated referral" : "Referral request received"}</h2>
              {referralReferenceId ? (
                <p>
                  <strong>{simulatedReferral ? "Simulation reference" : "Request reference"}:</strong>{" "}
                  {referralReferenceId}
                </p>
              ) : null}
              {simulatedReferral ? (
                <p>
                  Simulated result ({referralStatus.replaceAll("_", " ")}). No real provider
                  referral or notification was sent.
                </p>
              ) : (
                <p>
                  {referralStatus === "pending_operator_review"
                    ? "A Zenkai care navigator will review your consented request and coordinate with the selected provider. You will be notified once a provider is assigned."
                    : `Current status: ${referralStatus.replaceAll("_", " ")}.`}
                </p>
              )}
              {referralStatus === "mock_complete" && !publicDemo ? (
                <p>
                  Referral request has been recorded. A care navigator will review and coordinate
                  with a provider.
                </p>
              ) : null}
              {!publicDemo
                && !["completed", "provider_declined", "cancelled", "mock_complete"].includes(referralStatus) ? (
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => void handleRefreshReferralStatus()}
                  >
                    Refresh referral status
                  </button>
                ) : null}
            </section>
          ) : null}
          {auth.authenticated && !publicDemo ? (
            <section className="info-card">
              <div className="portal-card-heading">
                <h2>My care requests</h2>
                <button
                  type="button"
                  disabled={familyRequestsLoading}
                  onClick={() => void handleRefreshFamilyRequests()}
                >
                  Refresh
                </button>
              </div>
              {familyRequestsLoading && familyRequests.length === 0 ? (
                <p role="status">Loading your requests…</p>
              ) : null}
              {familyRequests.length === 0 && !familyRequestsLoading ? (
                <p>No account-owned care requests yet.</p>
              ) : null}
              {familyRequests.map((request) => (
                <article className="review-card family-request-row" key={request.reference_id}>
                  <p><strong>Reference:</strong> {request.reference_id}</p>
                  <p><strong>Provider:</strong> {request.provider_name || "Unavailable"}</p>
                  <p><strong>Status:</strong> {request.status.replaceAll("_", " ")}</p>
                  {["pending_operator_review", "contacted_provider", "provider_assigned"].includes(request.status) ? (
                    <button
                      type="button"
                      disabled={familyRequestsLoading}
                      onClick={() => void handleWithdrawFamilyRequest(request)}
                    >
                      Withdraw request
                    </button>
                  ) : null}
                </article>
              ))}
              {familyRequestsError ? <p role="alert">{familyRequestsError}</p> : null}
            </section>
          ) : null}
        </aside>
      </main>
    </div>
  );
}

export default App;
