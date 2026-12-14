import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import "./LandingPage.css";

export type LandingPageProps = {
  onStartCare: () => void;
  onTrackRequest: () => void;
  onBrowseProviders?: () => void;
  onPatientDashboard?: () => void;
  onPatientSignup?: () => void;
  onRunDemo?: () => void;
  publicDemo: boolean;
  onProviderApply: () => void;
  onStaffPortal: () => void;
  onAdminDashboard: () => void;
  onLogin: () => void;
  onProviderSignup: () => void;
  showPatientDashboard?: boolean;
  showStaffPortal: boolean;
  showProviderDashboard: boolean;
  showAdminDashboard: boolean;
  showSignOut: boolean;
  authLoading: boolean;
  accountError: string | null;
  userName: string | null;
  onLogout: () => void;
};

const challenges = [
  {
    title: "Fragmented Discovery",
    description:
      "Families spend days calling unverified directories after a sudden hospital discharge or stroke.",
    stat: "Care options",
    label: "can be difficult to compare",
    tone: "blue",
  },
  {
    title: "Form & Jargon Fatigue",
    description:
      "Stressed caregivers and seniors struggle with rigid medical portals and complex clinical terms.",
    stat: "One chat",
    label: "instead of a long intake form",
    tone: "violet",
  },
  {
    title: "Privacy & Cost Confusion",
    description:
      "Unclear ₹ pricing and sharing sensitive medical history over unencrypted third-party apps.",
    stat: "Your choice",
    label: "sharing requires your consent",
    tone: "orange",
  },
];

const getSteps = (publicDemo: boolean) => [
  {
    title: "Speak or Type Naturally",
    description:
      "Describe your parent's condition, city or PIN code, and monthly ₹ budget by chat or voice—no forms required.",
    color: "#2563eb",
  },
  {
    title: publicDemo ? "Care guidance & sample matching" : "Care guidance & verified matching",
    description: publicDemo
      ? "The app suggests a care category and ranks sample providers using care needs, location, budget, and preferences."
      : "The app suggests a care category and ranks verified providers using care needs, location, budget, and preferences.",
    color: "#8b5cf6",
  },
  {
    title: "Consent-led next steps",
    description: publicDemo
      ? "Evaluation mode records a simulated request. In live deployments, a consented request receives a tracking code for live provider updates."
      : "Sign in as a patient when selecting a verified provider, receive a permanent request ID, and follow coordinator and provider updates live.",
    color: "#f97316",
  },
];

const getInnovations = (publicDemo: boolean) => [
  {
    title: "Conversational Intake Agent",
    description: "A guided conversation collects care and contact details step by step.",
    tag: "Configured model + rules fallback",
    color: "violet",
  },
  {
    title: "Voice-First Accessibility",
    description: "Optional browser speech input and spoken replies where supported.",
    tag: "English speech; browser-dependent",
    color: "rose",
  },
  {
    title: "Consent and data controls",
    description:
      "Data processing depends on deployment settings; provider sharing requires explicit confirmation.",
    tag: "Privacy-first consent",
    color: "amber",
  },
  {
    title: "PIN-code and language matching",
    description:
      "Location and language preferences contribute to deterministic ranking of available listings.",
    tag: "Rule-based matching",
    color: "emerald",
  },
  {
    title: "Transparent ₹ Budgeting",
    description: publicDemo
      ? "Compare listed sample price ranges with the family's stated monthly budget."
      : "Compare transparent monthly provider fee ranges with your family budget.",
    tag: publicDemo ? "INR sample price ranges" : "INR pricing visibility",
    color: "blue",
  },
  {
    title: "Code-based Request Tracking",
    description:
      "Receive a permanent ZK request ID after booking—check high-level milestones anytime or track full history from your dashboard.",
    tag: "Live timeline updates",
    color: "cyan",
  },
];

const toolkit = [
  "Guided Intake State Machine",
  "Voice & Mic Input",
  "Live Progress Tracker",
  "Indian PIN Code Validation",
  "Marathi / Hindi / English Care Tags",
  "Structured Referral Summary",
  "Verified Provider Directory",
  "Public Request Tracking Codes",
];

function Reveal({
  children,
  className = "",
  delay = 0,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (!node || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.unobserve(entry.target);
        }
      },
      { threshold: 0.1, rootMargin: "0px 0px -50px 0px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      className={`zen-reveal${visible ? " is-visible" : ""} ${className}`}
      style={{ transitionDelay: `${delay}ms` } as CSSProperties}
    >
      {children}
    </div>
  );
}

function ArrowIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none">
      <path d="M5 12h14m-6-6 6 6-6 6" stroke="currentColor" strokeWidth="1.8" />
    </svg>
  );
}

function PlayIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor">
      <path d="M8 5.7c0-.8.9-1.3 1.6-.9l9.1 6.1c.6.4.6 1.2 0 1.6l-9.1 6.1c-.7.4-1.6-.1-1.6-.9V5.7Z" />
    </svg>
  );
}

export function LandingPage({
  onStartCare,
  onTrackRequest,
  onBrowseProviders,
  onPatientDashboard,
  onPatientSignup,
  onRunDemo,
  publicDemo,
  onProviderApply,
  onStaffPortal,
  onAdminDashboard,
  onLogin,
  onProviderSignup,
  showPatientDashboard = false,
  showStaffPortal,
  showProviderDashboard,
  showAdminDashboard,
  showSignOut,
  authLoading,
  accountError,
  userName,
  onLogout,
}: LandingPageProps) {
  const [scrolled, setScrolled] = useState(false);
  const [previewTab, setPreviewTab] = useState("Intake");
  const steps = getSteps(publicDemo);
  const innovations = getInnovations(publicDemo);

  useEffect(() => {
    const updateScroll = () => setScrolled(window.scrollY > 12);
    updateScroll();
    window.addEventListener("scroll", updateScroll, { passive: true });
    const handleShortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onStartCare();
      }
    };
    window.addEventListener("keydown", handleShortcut);
    return () => {
      window.removeEventListener("scroll", updateScroll);
      window.removeEventListener("keydown", handleShortcut);
    };
  }, [onStartCare]);

  return (
    <div className="landing-page">
      <div className="landing-backdrop" aria-hidden="true">
        <div className="landing-grid" />
        <div className="landing-glow landing-glow-top" />
        <div className="landing-glow landing-glow-bottom" />
      </div>

      <nav className={`landing-nav${scrolled ? " is-scrolled" : ""}`} aria-label="Main navigation">
        <div className="landing-nav-inner">
          <a className="landing-brand" href="#home" aria-label="Zenkai home">
            <span className="brand-symbol" aria-hidden="true">Z</span>
            <span>Zenkai <small>AI</small></span>
          </a>
          <div className="landing-nav-links">
            {onBrowseProviders ? (
              <button type="button" className="nav-plain" onClick={onBrowseProviders}>
                Browse Providers
              </button>
            ) : null}
            <button type="button" className="nav-plain" onClick={onStartCare}>
              Care Navigator
            </button>
            <button type="button" className="nav-plain" onClick={onTrackRequest}>
              Track Request
            </button>
            <a href="#how-it-works">How It Works</a>
            <button type="button" className="nav-plain" onClick={onProviderApply}>
              {showProviderDashboard ? "Provider Dashboard" : "For Providers"}
            </button>
            {showPatientDashboard && onPatientDashboard ? (
              <button type="button" className="nav-plain" onClick={onPatientDashboard}>
                My Dashboard
              </button>
            ) : null}
            {showStaffPortal ? (
              <button type="button" className="nav-plain" onClick={onStaffPortal}>
                Staff Operations
              </button>
            ) : null}
            {showAdminDashboard ? (
              <button type="button" className="nav-plain" onClick={onAdminDashboard}>
                Admin Dashboard
              </button>
            ) : null}
          </div>
          <div className="landing-nav-actions">
            {authLoading ? (
              <span className="nav-auth-status" role="status">Checking account…</span>
            ) : showSignOut ? (
              <div className="landing-nav-auth">
                <span className="nav-user-pill">{userName}</span>
                <button type="button" className="nav-auth-btn" onClick={onLogout}>
                  Sign out
                </button>
              </div>
            ) : (
              <div className="landing-nav-auth" role="group" aria-label="Account access">
                <button type="button" className="nav-auth-btn" onClick={onLogin}>
                  Log in
                </button>
                {onPatientSignup ? (
                  <button type="button" className="nav-auth-btn" onClick={onPatientSignup}>
                    Patient signup
                  </button>
                ) : null}
                <button type="button" className="nav-auth-btn" onClick={onProviderSignup}>
                  Create provider account
                </button>
              </div>
            )}
            <button type="button" className="nav-cta" onClick={onStartCare}>
              Start Care Intake <ArrowIcon />
            </button>
          </div>
        </div>
      </nav>

      {accountError ? (
        <p className="landing-account-error" role="alert">
          Your secure account could not be restored: {accountError}
        </p>
      ) : null}
      {showSignOut &&
      !authLoading &&
      !showPatientDashboard &&
      !showProviderDashboard &&
      !showAdminDashboard &&
      !showStaffPortal ? (
        <p className="landing-account-error" role="status">
          Signed in as {userName}. This account does not have provider or admin portal access—sign
          out and click &ldquo;Create provider account&rdquo; to register an organization.
        </p>
      ) : null}

      <main id="home">
        <section className="hero-section">
          <div className="hero-content">
            <Reveal>
              <div className="hero-kicker">
                <span className="status-dot" />
                CONSENT-LED CARE NAVIGATION
              </div>
              <h1>
                Compassionate elder care
                <span className="hero-gradient">guided by clear steps</span>
              </h1>
            </Reveal>
            <Reveal delay={90}>
              <p className="hero-description">
                Explore home care, recovery support, and senior living options through a guided AI
                conversation, check real provider availability, and track requests anytime.
              </p>
            </Reveal>
            {publicDemo ? (
              <Reveal delay={125}>
                <p className="deployment-note" role="note">
                  Simulated data: Evaluation deployments may process messages with a hosted AI
                  provider. Use only fictional details; provider listings and referrals are simulated.
                </p>
              </Reveal>
            ) : null}
            <Reveal delay={160}>
              <div className="hero-actions">
                <button type="button" className="button-primary" onClick={onStartCare}>
                  Start Care Navigation — It&apos;s Free <ArrowIcon />
                </button>
                {publicDemo && onRunDemo ? (
                  <button type="button" className="button-secondary" onClick={onRunDemo}>
                    <PlayIcon /> Watch Guided Demo
                  </button>
                ) : (
                  <button type="button" className="button-secondary" onClick={onTrackRequest}>
                    Track Existing Request
                  </button>
                )}
              </div>
            </Reveal>
            <Reveal delay={220}>
              <p className="keyboard-hint">
                Press <kbd>⌘</kbd> + <kbd>K</kbd> or speak directly with your microphone
              </p>
            </Reveal>
            <Reveal delay={280}>
              <div className="trust-strip">
                <p>Supporting Indian care pathways across</p>
                <div className="trust-tags">
                  <span>Post-Stroke Rehab</span>
                  <span>24x7 Home Nursing</span>
                  <span>Dementia &amp; Memory Care</span>
                  <span>Assisted Senior Living</span>
                  <span>Palliative Support</span>
                </div>
              </div>
            </Reveal>
          </div>
        </section>

        <section className="preview-section" aria-labelledby="preview-title">
          <Reveal className="section-heading centered">
            <p className="section-eyebrow">The Navigator</p>
            <h2 id="preview-title">
              Empathetic guidance.
              <br />
              <span>Clear next steps.</span>
            </h2>
          </Reveal>

          <Reveal className="macbook-wrap" delay={100}>
            <div className="macbook-shadow" />
            <div className="mac-screen">
              <div className="mac-camera">
                <span />
              </div>
              <div className="mac-menubar">
                <div className="mac-brand">
                  <span className="mini-mark">Z</span> Zenkai
                </div>
                <div className="mac-tabs" role="tablist" aria-label="Navigator preview">
                  {["Intake", "Providers", "Referrals"].map((tab) => (
                    <button
                      type="button"
                      role="tab"
                      aria-selected={previewTab === tab}
                      className={previewTab === tab ? "active" : ""}
                      key={tab}
                      onClick={() => setPreviewTab(tab)}
                    >
                      {tab}
                    </button>
                  ))}
                </div>
                <span className="local-badge">
                  <span /> {publicDemo ? "ILLUSTRATIVE DEMO" : "LIVE WORKFLOW"}
                </span>
              </div>
              <div className="browser-bar">
                <div className="traffic-lights" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </div>
                <div className="browser-address">
                  <span>⌑</span> zenkai.care/care
                </div>
                <span className="browser-menu" aria-hidden="true">
                  •••
                </span>
              </div>
              <div className="preview-app">
                <aside className="preview-sidebar">
                  <div className="preview-side-brand">
                    <span className="mini-mark">Z</span>
                    <strong>ZENKAI</strong>
                  </div>
                  <p className="side-label">CARE WORKSPACE</p>
                  <span className="side-link selected">
                    ◉ <span>New intake</span>
                  </span>
                  <span className="side-link">
                    ⌂ <span>Verified providers</span>
                  </span>
                  <span className="side-link">
                    ▤ <span>Request tracking</span>
                  </span>
                  <div className="privacy-note">
                    <span>✦</span>
                    <div>
                      <strong>{publicDemo ? "Demo scenario" : "Consent protected"}</strong>
                      <small>{publicDemo ? "Fictional details" : "Code-based tracking"}</small>
                    </div>
                  </div>
                </aside>
                <div className="preview-content">
                  <div className="preview-content-top">
                    <div>
                      <small>CARE NAVIGATION / INTAKE</small>
                      <h3>
                        {previewTab === "Intake"
                          ? "A clear next step, together."
                          : previewTab === "Providers"
                            ? "Verified options near you"
                            : "Trackable provider handoff"}
                      </h3>
                    </div>
                    <span className="demo-status">
                      <i /> {publicDemo ? "SAMPLE VIEW" : "DIRECT HANDOFF"}
                    </span>
                  </div>
                  {previewTab === "Intake" ? (
                    <>
                      <div className="preview-message">
                        <span className="assistant-avatar">Z</span>
                        <p>
                          Tell us your loved one&apos;s care needs, city or PIN code, and budget so
                          we can match verified elder-care organizations.
                        </p>
                      </div>
                      <div className="case-card">
                        <div className="case-card-heading">
                          <span>CARE SUMMARY</span>
                          <span className="case-tag">
                            {publicDemo ? "DEMO PROFILE" : "STRUCTURED INTAKE"}
                          </span>
                        </div>
                        <div className="case-details">
                          <div>
                            <small>CARE TYPE</small>
                            <strong>Post-stroke home nursing</strong>
                          </div>
                          <div>
                            <small>LOCATION</small>
                            <strong>City &amp; 6-digit PIN</strong>
                          </div>
                          <div>
                            <small>LANGUAGES</small>
                            <strong>Regional language filter</strong>
                          </div>
                          <div>
                            <small>MONTHLY BUDGET</small>
                            <strong>Matched within INR range</strong>
                          </div>
                        </div>
                        <div className="match-summary">
                          <span className="match-check">✓</span>
                          <strong>{publicDemo ? "Sample listings ranked" : "Verified directory matching"}</strong>
                          <small>
                            {publicDemo
                              ? "Demo data — no real provider contacted"
                              : "Consented requests receive a live ZNK tracking code"}
                          </small>
                        </div>
                      </div>
                    </>
                  ) : previewTab === "Providers" ? (
                    <div className="preview-provider-list">
                      {[
                        "Post-Stroke Home Nursing",
                        "Skilled Memory & Dementia Care",
                        "Assisted Senior Rehabilitation",
                      ].map((service, index) => (
                        <article key={service}>
                          <span className="provider-number">0{index + 1}</span>
                          <div>
                            <strong>{service}</strong>
                            <small>Verified license · Language &amp; service radius checked</small>
                          </div>
                          <b>INR Range</b>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <div className="preview-referral">
                      <div className="referral-check">✓</div>
                      <h4>Tracking code issued</h4>
                      <p>
                        Once you confirm consent, your request reaches the provider&apos;s live
                        dashboard and you get a tracking code to monitor every update.
                      </p>
                      <span>
                        {publicDemo ? "SIMULATED REFERRAL · EVALUATION MODE" : "REAL-TIME TRACKING CODE"}
                      </span>
                    </div>
                  )}
                  <div className="preview-composer">
                    <span>Tell Zenkai what matters most...</span>
                    <span className="composer-mic">◉</span>
                    <span className="composer-send">↑</span>
                  </div>
                </div>
              </div>
              <div className="mac-hinge" />
            </div>
            <div className="mac-base">
              <span />
            </div>
            <p className="preview-caption">
              {publicDemo
                ? "Evaluation preview with simulated fixtures."
                : "Families complete intake without registration; care agencies manage verification and requests from the Provider Dashboard."}
            </p>
          </Reveal>
        </section>

        <section className="challenge-section" aria-labelledby="challenge-title">
          <div className="challenge-frame" />
          <div className="section-inner">
            <Reveal className="section-heading centered">
              <div className="section-pill">
                <i /> THE CHALLENGE <i />
              </div>
              <h2 id="challenge-title">
                Why Current Elder-Care
                <br />
                <span>Navigation Falls Short</span>
              </h2>
              <p>Families deserve a clearer, calmer way to find the right support.</p>
            </Reveal>
            <div className="challenge-grid">
              {challenges.map((item, index) => (
                <Reveal key={item.title} delay={index * 100}>
                  <article className={`challenge-card tone-${item.tone}`}>
                    <div className="card-number">
                      <span>0{index + 1}</span>
                      <i />
                    </div>
                    <h3>{item.title}</h3>
                    <p>{item.description}</p>
                    <div className="stat-block">
                      <strong>{item.stat}</strong>
                      <span>{item.label}</span>
                    </div>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section id="how-it-works" className="steps-section" aria-labelledby="steps-title">
          <div className="section-inner">
            <Reveal className="section-heading steps-heading">
              <div className="section-pill light">
                <i /> HOW IT WORKS
              </div>
              <h2 id="steps-title">
                Three Steps to
                <br />
                <span>an Informed Care Choice</span>
              </h2>
              <p>From first conversation to a structured next step—without complicated forms.</p>
            </Reveal>
            <div className="steps-list">
              <div className="steps-rail" />
              {steps.map((step, index) => (
                <Reveal key={step.title} delay={index * 120}>
                  <article className={`step-card step-offset-${index}`}>
                    <span className="step-marker" style={{ backgroundColor: step.color }}>
                      {`0${index + 1}`}
                    </span>
                    <div className="step-copy">
                      <h3>{step.title}</h3>
                      <p>{step.description}</p>
                    </div>
                    <span className="step-arrow">
                      <ArrowIcon />
                    </span>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section id="innovation" className="innovation-section" aria-labelledby="innovation-title">
          <div className="innovation-frame" />
          <div className="section-inner">
            <Reveal className="section-heading centered">
              <div className="section-pill dark">
                <i /> INNOVATION <i />
              </div>
              <h2 id="innovation-title">
                What Makes Zenkai
                <br />
                <span>Different</span>
              </h2>
              <p>Thoughtful technology for real-world family care decisions.</p>
            </Reveal>
            <div className="innovation-grid">
              {innovations.map((feature, index) => (
                <Reveal key={feature.title} delay={index * 70}>
                  <article className={`innovation-card accent-${feature.color}`}>
                    <div className="card-number">
                      <span>0{index + 1}</span>
                      <i />
                    </div>
                    <h3>{feature.title}</h3>
                    <p>{feature.description}</p>
                    <span className="feature-tag">{feature.tag}</span>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section className="toolkit-section" aria-labelledby="toolkit-title">
          <div className="section-inner">
            <Reveal className="section-heading centered">
              <div className="section-pill toolkit-pill">
                <i /> COMPLETE TOOLKIT
              </div>
              <h2 id="toolkit-title">
                Care-Navigation
                <br />
                <span>Tools</span>
              </h2>
            </Reveal>
            <div className="toolkit-grid">
              {toolkit.map((item, index) => (
                <Reveal
                  key={item}
                  delay={index * 45}
                  className={index === 0 || index === 7 ? "toolkit-featured" : ""}
                >
                  <article className={`toolkit-card toolkit-${index}`}>
                    <span className="toolkit-icon" aria-hidden="true">
                      {["✦", "◉", "◔", "⌖", "文", "▤", "◫", "↗"][index]}
                    </span>
                    <div>
                      <span className="toolkit-index">0{index + 1}</span>
                      <h3>{item}</h3>
                    </div>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section className="bottom-cta">
          <div className="cta-glow" aria-hidden="true" />
          <Reveal className="cta-content">
            <span className="cta-tag">
              Verified providers <i /> Live request updates
            </span>
            <h2>
              Ready to Find the
              <br />
              Right Care?
            </h2>
            <p>
              Start a guided voice or text consultation with Zenkai and receive matched elder-care
              options with direct request tracking.
            </p>
            <div className="hero-actions">
              <button type="button" className="button-primary cta-primary" onClick={onStartCare}>
                Launch Care Assistant <ArrowIcon />
              </button>
              {publicDemo && onRunDemo ? (
                <button type="button" className="button-secondary cta-secondary" onClick={onRunDemo}>
                  <PlayIcon /> Run Live Demo
                </button>
              ) : (
                <button type="button" className="button-secondary cta-secondary" onClick={onTrackRequest}>
                  Track a Request
                </button>
              )}
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="footer-main">
          <div className="footer-brand">
            <a className="landing-brand" href="#home">
              <span className="brand-symbol">Z</span>
              <span>Zenkai</span>
            </a>
            <p>
              {publicDemo
                ? "Elder-care navigation evaluation with simulated provider matching."
                : "Elder-care navigation with verified provider onboarding and code-based tracking."}
            </p>
          </div>
          <div className="footer-links">
            <h3>Explore</h3>
            <button type="button" onClick={onStartCare}>
              Care Navigator
            </button>
            <button type="button" onClick={onTrackRequest}>
              Track Request
            </button>
            <a href="#how-it-works">How It Works</a>
            <a href="#innovation">Capabilities</a>
            {publicDemo && onRunDemo ? (
              <button type="button" onClick={onRunDemo}>
                Guided Demo
              </button>
            ) : null}
            <button type="button" onClick={onProviderApply}>
              Provider Dashboard
            </button>
            {showStaffPortal ? (
              <button type="button" onClick={onStaffPortal}>
                Staff portal
              </button>
            ) : null}
            <a href="/privacy">Privacy Policy</a>
            <a href="/terms">Terms</a>
            <a href="/contact">Contact / Support</a>
          </div>
          <div className="footer-built">
            <h3>Built With</h3>
            <div className="built-tags">
              {[
                "React 19",
                "Vite",
                "FastAPI",
                "PostgreSQL",
                "Ollama / Groq (configurable)",
                "JWT Auth",
                "Browser speech",
              ].map((tag) => (
                <span key={tag}>{tag}</span>
              ))}
            </div>
          </div>
        </div>
        <div className="footer-bottom">
          <span>© 2026 Zenkai. AI-Powered Elder-Care Navigation System.</span>
          <span>
            Consent-led data handling <i /> Tracking code status lookup
          </span>
        </div>
      </footer>
    </div>
  );
}

export default LandingPage;
