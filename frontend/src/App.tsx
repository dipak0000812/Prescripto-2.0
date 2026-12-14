import {
  lazy,
  Suspense,
  useCallback,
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
  getSession,
  intakeFieldLabel,
  selectProvider,
  sendMessageStream,
  startContactVerification,
} from "./api";
import type { MatchResult, SessionDetail, SessionMessage } from "./api";
import { useAuthSession } from "./authContext";
import { contactPhoneConfigured, contactPhoneDisplay, contactPhoneTelUri } from "./contact";
import { isPublicDemoMode } from "./demoMode";
import LandingPage from "./LandingPage";
import { abortListening, isMicSupported, listenForSpeech, requestMicAccess } from "./mic";
import NotificationBell from "./NotificationBell";
import {
  isPatientIdentity,
  parseProviderIdFromPath,
  parseRoute,
  resolvePostAuthRoute,
  routeToPath,
  type AppRoute,
} from "./routing";
import {
  enqueueSpeech,
  isSpeechSupported,
  prepareSpeechVoices,
  resetSpeechQueue,
  stopSpeech,
  waitForSpeechToFinish,
} from "./speech";
import "./App.css";

const ProviderDashboardPage = lazy(() => import("./ProviderDashboard"));
const StaffPortalPage = lazy(() => import("./PortalPages"));
const AdminDashboardPage = lazy(() => import("./AdminDashboard"));
const LazyPatientDashboard = lazy(() => import("./PatientDashboard"));
const LazyProviderDirectory = lazy(() => import("./ProviderDirectoryPage"));
const LazyProviderProfile = lazy(() =>
  import("./ProviderDirectoryPage").then((mod) => ({ default: mod.ProviderProfilePage })),
);
const TrackRequestPage = lazy(() => import("./TrackRequestPage"));
const LegalPages = lazy(() => import("./LegalPages"));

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

function readTrackingCodeFromSearch(search: string): string {
  return new URLSearchParams(search).get("code")?.trim().toUpperCase() ?? "";
}

function App() {
  const auth = useAuthSession();
  const [route, setRoute] = useState<AppRoute>(() =>
    parseRoute(window.location.pathname, window.location.search),
  );
  const [selectedProviderProfileId, setSelectedProviderProfileId] = useState<string | null>(() =>
    parseProviderIdFromPath(window.location.pathname),
  );
  const [initialTrackingCode, setInitialTrackingCode] = useState<string>(() =>
    readTrackingCodeFromSearch(window.location.search),
  );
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
  const [referralTrackingCode, setReferralTrackingCode] = useState<string | null>(null);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [contactVerified, setContactVerified] = useState(false);
  const [verificationSent, setVerificationSent] = useState(false);
  const [verificationCode, setVerificationCode] = useState("");
  const [shareConsent, setShareConsent] = useState(false);
  const [demoRunning, setDemoRunning] = useState(false);
  const [liveUserTranscript, setLiveUserTranscript] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const micEnabledRef = useRef(false);
  const runDemoOnWorkspaceOpenRef = useRef(false);
  const preservingSelectionRef = useRef(false);
  const lastSubjectRef = useRef<string | null>(null);

  const speechSupported = useMemo(() => isSpeechSupported(), []);
  const micSupported = useMemo(() => isMicSupported(), []);
  const publicDemo = useMemo(() => isPublicDemoMode(), []);
  const simulatedReferral = publicDemo || referralStatus === "mock_complete";
  const requirePhoneVerification = import.meta.env.PROD && !publicDemo;

  const navigateTo = useCallback(
    (
      nextRoute: Exclude<AppRoute, "legal">,
      options?: { trackingCode?: string | null; providerId?: string | null; replace?: boolean },
    ) => {
      const code = options?.trackingCode?.trim().toUpperCase() ?? "";
      if (nextRoute === "track") {
        setInitialTrackingCode(code);
      }
      if (nextRoute === "providerProfile") {
        setSelectedProviderProfileId(options?.providerId ?? null);
      }
      const nextUrl = routeToPath(nextRoute, {
        trackingCode: code,
        providerId: options?.providerId ?? null,
      });
      const method = options?.replace ? "replaceState" : "pushState";
      if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
        window.history[method](window.history.state, "", nextUrl);
      }
      setRoute(nextRoute);
    },
    [],
  );

  useEffect(() => {
    const handlePopState = () => {
      setRoute(parseRoute(window.location.pathname, window.location.search));
      setSelectedProviderProfileId(parseProviderIdFromPath(window.location.pathname));
      setInitialTrackingCode(readTrackingCodeFromSearch(window.location.search));
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  useEffect(() => {
    micEnabledRef.current = micEnabled;
  }, [micEnabled]);

  useEffect(() => {
    if (!auth.authenticated) {
      if (lastSubjectRef.current !== null) {
        lastSubjectRef.current = null;
        if (
          route === "provider" ||
          route === "staff" ||
          route === "admin" ||
          route === "dashboard"
        ) {
          navigateTo("landing", { replace: true });
        }
      }
      return;
    }
    if (auth.accountLoading) {
      return;
    }
    const currentSubject = auth.subject ?? auth.userName ?? "__authenticated__";
    if (lastSubjectRef.current !== currentSubject) {
      lastSubjectRef.current = currentSubject;
      const preserveSelection = preservingSelectionRef.current;
      preservingSelectionRef.current = false;
      const nextRoute = resolvePostAuthRoute(route, {
        roles: auth.roles,
        permissions: auth.permissions,
      }, { preserveSelectionRoute: preserveSelection });
      if (nextRoute !== route && nextRoute !== "legal") {
        navigateTo(nextRoute, { replace: true });
      }
    }
  }, [
    auth.accountLoading,
    auth.authenticated,
    auth.subject,
    auth.userName,
    auth.roles,
    auth.permissions,
    navigateTo,
    route,
  ]);

  useEffect(() => {
    if (route !== "care") {
      return;
    }
    if (runDemoOnWorkspaceOpenRef.current) {
      runDemoOnWorkspaceOpenRef.current = false;
      return;
    }
    if (!sessionId) {
      void bootstrapSession();
    }
  }, [route, sessionId]);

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
    if (detail.referral?.tracking_code) {
      setReferralTrackingCode(detail.referral.tracking_code);
    }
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
        reply.state === "DISCLOSURE_AND_CONSENT" &&
        reply.intake.consent?.consent_to_store_information !== true;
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
    if (!publicDemo || loading || demoRunning) {
      return;
    }
    setDemoRunning(true);
    setLoading(true);
    setError(null);
    setMatches([]);
    setCareRecommendation(undefined);
    setReferralStatus(null);
    setReferralReferenceId(null);
    setReferralTrackingCode(null);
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

  async function requestPatientAuth(): Promise<boolean> {
    preservingSelectionRef.current = true;
    const ok = await auth.login({ role: "patient", screenHint: "signup" });
    if (!ok) {
      preservingSelectionRef.current = false;
    }
    return ok;
  }

  async function handleSelectProvider(providerId: string) {
    if (!sessionId) {
      return;
    }
    if (!publicDemo && !auth.authenticated) {
      const signedIn = await requestPatientAuth();
      if (!signedIn) {
        return;
      }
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
        true,
        sendDirectly,
      );
      setReferralStatus(referral.status);
      setReferralReferenceId(referral.reference_id);
      if (referral.tracking_code) {
        setReferralTrackingCode(referral.tracking_code);
      }
      await refreshSession(sessionId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to submit referral");
    } finally {
      setLoading(false);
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
      setReferralTrackingCode(detail.referral?.tracking_code ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to refresh referral status");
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

  function returnHome() {
    handleDisableMic();
    stopSpeech();
    navigateTo("landing");
  }

  function openDemoWorkspace() {
    runDemoOnWorkspaceOpenRef.current = true;
    navigateTo("care");
    void handleRunDemo();
  }

  if (route === "legal") {
    return (
      <Suspense fallback={<p role="status">Loading page…</p>}>
        <LegalPages />
      </Suspense>
    );
  }

  if (route === "provider") {
    return (
      <Suspense fallback={<p role="status">Loading provider dashboard…</p>}>
        <ProviderDashboardPage key={auth.subject ?? "anon"} onBack={returnHome} />
      </Suspense>
    );
  }

  if (route === "staff") {
    return (
      <Suspense fallback={<p role="status">Loading staff dashboard…</p>}>
        <StaffPortalPage key={auth.subject ?? "anon"} onBack={returnHome} />
      </Suspense>
    );
  }

  if (route === "admin") {
    return (
      <Suspense fallback={<p role="status">Loading admin dashboard…</p>}>
        <AdminDashboardPage key={auth.subject ?? "anon"} onBack={returnHome} />
      </Suspense>
    );
  }

  if (route === "track") {
    return (
      <Suspense fallback={<p role="status">Loading tracking page…</p>}>
        <TrackRequestPage
          initialCode={initialTrackingCode}
          onBack={returnHome}
          onStartCare={() => navigateTo("care")}
        />
      </Suspense>
    );
  }

  if (route === "providers") {
    return (
      <Suspense fallback={<p role="status">Loading verified providers…</p>}>
        <LazyProviderDirectory
          onBack={returnHome}
          onStartCare={() => navigateTo("care")}
          onGoToDashboard={() => navigateTo("dashboard")}
          onSelectProvider={(providerId) =>
            navigateTo("providerProfile", { providerId })
          }
        />
      </Suspense>
    );
  }

  if (route === "providerProfile" && selectedProviderProfileId) {
    return (
      <Suspense fallback={<p role="status">Loading provider profile…</p>}>
        <LazyProviderProfile
          providerId={selectedProviderProfileId}
          onBack={returnHome}
          onSelectProvider={(id) =>
            id
              ? navigateTo("providerProfile", { providerId: id })
              : navigateTo("providers")
          }
          onGoToDashboard={() => navigateTo("dashboard")}
          onTrackCode={(code) => navigateTo("track", { trackingCode: code })}
          onRequestPatientAuth={requestPatientAuth}
        />
      </Suspense>
    );
  }

  if (route === "dashboard") {
    return (
      <Suspense fallback={<p role="status">Loading care dashboard…</p>}>
        <LazyPatientDashboard
          key={auth.subject ?? "anon"}
          onBack={returnHome}
          onBrowseProviders={() => navigateTo("providers")}
          onOpenProviderProfile={(providerId) =>
            navigateTo("providerProfile", { providerId })
          }
          onTrackCode={(code) => navigateTo("track", { trackingCode: code })}
        />
      </Suspense>
    );
  }

  if (route === "landing") {
    const showPatientDashboard =
      auth.authenticated &&
      isPatientIdentity({ roles: auth.roles, permissions: auth.permissions });
    return (
      <LandingPage
        onStartCare={() => navigateTo("care")}
        onBrowseProviders={() => navigateTo("providers")}
        onTrackRequest={() => navigateTo("track")}
        onPatientDashboard={() => navigateTo("dashboard")}
        onPatientSignup={() =>
          void auth.login({ role: "patient", screenHint: "signup" })
        }
        onRunDemo={publicDemo ? openDemoWorkspace : undefined}
        publicDemo={publicDemo}
        onProviderApply={() => navigateTo("provider")}
        onStaffPortal={() => navigateTo("staff")}
        onAdminDashboard={() => navigateTo("admin")}
        onLogin={() => void auth.login()}
        onProviderSignup={() =>
          void auth.login({ role: "provider_applicant", screenHint: "signup" })
        }
        showPatientDashboard={showPatientDashboard}
        showStaffPortal={
          auth.permissions.includes("read:operator") ||
          auth.permissions.includes("manage:providers") ||
          auth.permissions.includes("manage:referrals")
        }
        showProviderDashboard={
          auth.roles.includes("provider_applicant") || auth.roles.includes("provider")
        }
        showAdminDashboard={
          auth.permissions.includes("view:admin_dashboard") || auth.roles.includes("admin")
        }
        showSignOut={auth.authenticated}
        authLoading={auth.loading}
        accountError={auth.accountError}
        userName={auth.userName}
        onLogout={() => void auth.logout()}
      />
    );
  }

  return (
    <div className="app-shell">
      <div className="workspace-topbar">
        <button type="button" onClick={returnHome}>
          <span aria-hidden="true">←</span> Back to Home
        </button>
        <span>
          ZENKAI <i /> CARE NAVIGATOR
        </span>
        <button
          type="button"
          className="ghost-button"
          onClick={() => navigateTo("providers")}
        >
          Browse providers
        </button>
        {auth.authenticated &&
        isPatientIdentity({ roles: auth.roles, permissions: auth.permissions }) ? (
          <button
            type="button"
            className="ghost-button"
            onClick={() => navigateTo("dashboard")}
          >
            My dashboard
          </button>
        ) : null}
        <button
          type="button"
          className="ghost-button"
          onClick={() => navigateTo("track", { trackingCode: referralTrackingCode })}
        >
          Track request
        </button>
        <NotificationBell key={auth.subject ?? "anon"} />
        {auth.authenticated ? (
          <div className="workspace-account">
            <span>{auth.userName}</span>
            <button type="button" onClick={() => void auth.logout()}>
              Sign out
            </button>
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
                A compassionate guide for Indian families exploring elder-care options — by text or
                voice.
              </p>
              {!publicDemo && contactPhoneConfigured() ? (
                <p className="contact-phone">
                  Call Zenkai <a href={contactPhoneTelUri()}>{contactPhoneDisplay()}</a>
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
              {publicDemo ? (
                <button
                  type="button"
                  className="header-pill header-pill-primary"
                  title="Replay the Pune post-stroke demo scenario"
                  disabled={loading || demoRunning}
                  onClick={() => void handleRunDemo()}
                >
                  {demoRunning ? "Demo…" : "Run demo"}
                </button>
              ) : null}
            </div>
          </div>
        </div>
      </header>

      {publicDemo ? (
        <div className="demo-banner" role="note">
          <strong>Simulated data:</strong> Evaluation mode is active. Providers shown are fictional
          demo entries and referrals are simulated.
        </div>
      ) : null}
      {!publicDemo ? (
        <details className="privacy-disclosure">
          <summary>How Zenkai handles your information</summary>
          <p>
            Care details are processed with your consent to match verified care agencies. After you
            choose a provider and confirm referral consent, your request goes directly to that
            provider&apos;s live dashboard and you receive a tracking code to check status updates
            anytime without creating an account. This service is not emergency care; call 112 or 108
            in an emergency.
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
                  <button
                    type="button"
                    className="ghost-button"
                    onClick={() => speak(message.content)}
                  >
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
                const complete = completionPercent > 0 ? !missingFields.includes(field) : false;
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
                      {match.provider_type.replaceAll("_", " ")} · {match.city}, {match.state}{" "}
                      {match.postal_code}
                    </p>
                    <p className="provider-pricing">
                      ₹{match.monthly_min.toLocaleString("en-IN")}–₹
                      {match.monthly_max.toLocaleString("en-IN")} / month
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
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
                      {match.verification_status === "verified" ? (
                        <button
                          type="button"
                          className="ghost-button"
                          onClick={() =>
                            navigateTo("providerProfile", { providerId: match.provider_id })
                          }
                        >
                          Open profile & book dates
                        </button>
                      ) : null}
                      <button
                        type="button"
                        disabled={loading || Boolean(referralStatus)}
                        onClick={() => void handleSelectProvider(match.provider_id)}
                      >
                        {selectedProviderId === match.provider_id
                          ? "Selected"
                          : "Choose this provider"}
                      </button>
                    </div>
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

          {selectedProviderId && (!referralStatus || referralStatus === "awaiting_confirmation") ? (
            <section className="info-card referral-consent-card">
              <p className="portal-kicker">YOUR CHOICE · YOUR CONSENT</p>
              <h2>Request care from your selected provider</h2>
              <p>
                {publicDemo
                  ? "Demo only: recording this choice does not contact real staff or a provider."
                  : "Your request goes to the selected provider's dashboard after you confirm consent below, and you will receive a tracking code."}
              </p>
              {!contactVerified && requirePhoneVerification ? (
                <div className="contact-verification">
                  <h3>Verify your contact number</h3>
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
                    loading ||
                    !shareConsent ||
                    (requirePhoneVerification && !contactVerified)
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
                      loading ||
                      !shareConsent ||
                      (requirePhoneVerification && !contactVerified)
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
              {referralTrackingCode ? (
                <p>
                  <strong>Tracking code:</strong> <code>{referralTrackingCode}</code>
                </p>
              ) : null}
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
                    ? "A Zenkai care navigator will review your consented request and coordinate with the selected provider."
                    : `Current status: ${referralStatus.replaceAll("_", " ")}.`}
                </p>
              )}
              <div className="composer-actions">
                {referralTrackingCode ? (
                  <button
                    type="button"
                    onClick={() =>
                      navigateTo("track", { trackingCode: referralTrackingCode })
                    }
                  >
                    Track this request
                  </button>
                ) : null}
                {!publicDemo &&
                !["completed", "provider_declined", "cancelled", "mock_complete"].includes(
                  referralStatus,
                ) ? (
                  <button
                    type="button"
                    className="secondary"
                    disabled={loading}
                    onClick={() => void handleRefreshReferralStatus()}
                  >
                    Refresh referral status
                  </button>
                ) : null}
              </div>
            </section>
          ) : null}
        </aside>
      </main>
    </div>
  );
}

export default App;
