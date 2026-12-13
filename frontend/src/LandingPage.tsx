import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import {
  deleteSavedFamilyProfiles,
  resumeFamilyProfile,
  startFamilyProfileResume,
  verifyFamilyProfileResume,
} from "./api";
import type { ResumedSession, SavedFamilyProfileSummary } from "./api";
import "./LandingPage.css";

type LandingPageProps = {
  onStartCare: () => void;
  onRunDemo: () => void;
  onProviderApply: () => void;
  onStaffPortal: () => void;
  onPatientDashboard: () => void;
  onAdminDashboard: () => void;
  onPatientAuthentication: (signUp: boolean) => void;
  onResumeSession: (session: ResumedSession) => void;
  allowProfileResume: boolean;
  showStaffPortal: boolean;
  showPatientDashboard: boolean;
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

const steps = [
  {
    title: "Speak or Type Naturally",
    description:
      "Describe your parent's condition, city or PIN code, and monthly ₹ budget by chat or voice—no forms required.",
    color: "#2563eb",
  },
  {
    title: "Care guidance & sample matching",
    description:
      "The app suggests a care category and ranks sample providers using care needs, location, budget, and preferences.",
    color: "#8b5cf6",
  },
  {
    title: "Consent-led next steps",
    description:
      "The public demo records a simulation. In configured production, a consented request goes to Zenkai staff for manual coordination.",
    color: "#f97316",
  },
];

const innovations = [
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
    description: "Data processing depends on deployment settings; provider sharing requires a separate confirmation.",
    tag: "Review deployment privacy",
    color: "amber",
  },
  {
    title: "PIN-code and language matching",
    description: "Location and language preferences contribute to deterministic ranking of available listings.",
    tag: "Rule-based matching",
    color: "emerald",
  },
  {
    title: "Transparent ₹ Budgeting",
    description: "Compare listed sample price ranges with the family's stated monthly budget.",
    tag: "INR sample price ranges",
    color: "blue",
  },
  {
    title: "Consent-led provider contact",
    description: "Send a consented request to an approved provider or ask Zenkai staff to coordinate.",
    tag: "Patient chooses the handoff",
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
  "Database-backed sessions with retention",
  "Zero Login Friction",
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
    if (!node) return;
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

function LandingPage({
  onStartCare,
  onRunDemo,
  onProviderApply,
  onStaffPortal,
  onPatientDashboard,
  onAdminDashboard,
  onPatientAuthentication,
  onResumeSession,
  allowProfileResume,
  showStaffPortal,
  showPatientDashboard,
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
  const [resumeOpen, setResumeOpen] = useState(false);
  const [resumePhone, setResumePhone] = useState("");
  const [resumeCode, setResumeCode] = useState("");
  const [resumeToken, setResumeToken] = useState<string | null>(null);
  const [savedProfiles, setSavedProfiles] = useState<SavedFamilyProfileSummary[]>([]);
  const [resumeMessage, setResumeMessage] = useState("");
  const [resumeError, setResumeError] = useState<string | null>(null);
  const [resumeLoading, setResumeLoading] = useState(false);
  const [profileDeleted, setProfileDeleted] = useState(false);

  function closeResumeDialog() {
    setResumeOpen(false);
    setResumePhone("");
    setResumeCode("");
    setResumeToken(null);
    setSavedProfiles([]);
    setResumeMessage("");
    setResumeError(null);
    setProfileDeleted(false);
  }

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

  async function requestResumeCode() {
    setResumeLoading(true);
    setResumeError(null);
    try {
      const result = await startFamilyProfileResume(resumePhone);
      setResumeMessage(result.message);
    } catch (cause) {
      setResumeError(cause instanceof Error ? cause.message : "Unable to request a code");
    } finally {
      setResumeLoading(false);
    }
  }

  async function verifyResumeCode() {
    setResumeLoading(true);
    setResumeError(null);
    try {
      const result = await verifyFamilyProfileResume(resumePhone, resumeCode.trim());
      if (!result.verified) {
        setResumeError(
          "The code could not be verified, or no active saved profile was found. Check the number and code.",
        );
        return;
      }
      if (!result.resume_token || result.profiles.length === 0) {
        setResumeError("No unexpired saved profile was found for this number.");
        return;
      }
      setResumeToken(result.resume_token);
      setSavedProfiles(result.profiles);
      setResumeMessage("Choose the saved profile you want to use.");
    } catch (cause) {
      setResumeError(cause instanceof Error ? cause.message : "Unable to verify this number");
    } finally {
      setResumeLoading(false);
    }
  }

  async function openSavedProfile(profile: SavedFamilyProfileSummary) {
    if (!resumeToken) {
      setResumeError("Your verification expired. Start again to request a new code.");
      return;
    }
    setResumeLoading(true);
    setResumeError(null);
    try {
      const session = await resumeFamilyProfile(profile.profile_id, resumeToken);
      closeResumeDialog();
      onResumeSession(session);
    } catch (cause) {
      setResumeError(cause instanceof Error ? cause.message : "Unable to resume this profile");
    } finally {
      setResumeLoading(false);
    }
  }

  async function deleteSavedProfiles() {
    if (!resumeToken || !window.confirm("Delete all saved care-profile data for this number?")) {
      return;
    }
    setResumeLoading(true);
    setResumeError(null);
    try {
      await deleteSavedFamilyProfiles(resumeToken);
      setSavedProfiles([]);
      setResumeToken(null);
      setResumeMessage("Saved profile data has been deleted.");
      setProfileDeleted(true);
    } catch (cause) {
      setResumeError(cause instanceof Error ? cause.message : "Unable to delete saved profiles");
    } finally {
      setResumeLoading(false);
    }
  }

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
            <button type="button" className="nav-plain" onClick={onStartCare}>Care Navigator</button>
            <a href="#how-it-works">How It Works</a>
            <a href="#innovation">Capabilities</a>
            <button type="button" className="nav-plain" onClick={onProviderApply}>
              {showProviderDashboard ? "Provider Dashboard" : "For Providers"}
            </button>
            {showStaffPortal ? (
              <button type="button" className="nav-plain" onClick={onStaffPortal}>
                Staff Operations
              </button>
            ) : null}
            {showPatientDashboard ? (
              <button type="button" className="nav-plain" onClick={onPatientDashboard}>
                Patient Dashboard
              </button>
            ) : null}
            {showAdminDashboard ? (
              <button type="button" className="nav-plain" onClick={onAdminDashboard}>
                Admin Dashboard
              </button>
            ) : null}
            {authLoading ? (
              <span role="status">Checking account…</span>
            ) : showSignOut ? (
              <>
                <span>{userName}</span>
                <button type="button" className="nav-plain" onClick={onLogout}>
                  Sign out
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="nav-plain"
                  onClick={() => onPatientAuthentication(false)}
                >
                  Log in
                </button>
                <button
                  type="button"
                  className="nav-plain"
                  onClick={() => onPatientAuthentication(true)}
                >
                  Create account
                </button>
              </>
            )}
          </div>
          <button type="button" className="nav-cta" onClick={onStartCare}>
            Start Care Intake <ArrowIcon />
          </button>
        </div>
      </nav>

      {accountError ? (
        <p className="landing-account-error" role="alert">
          Your secure account could not be restored: {accountError}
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
                Explore home care, recovery support, and senior living options through a guided
                conversation. Type or use browser speech when available.
              </p>
            </Reveal>
            <Reveal delay={125}>
              <p className="deployment-note" role="note">
                Evaluation deployments may process messages with a hosted AI provider. Use only
                fictional details; provider listings and referrals are simulated.
              </p>
            </Reveal>
            <Reveal delay={160}>
              <div className="hero-actions">
                <button type="button" className="button-primary" onClick={onStartCare}>
                  Start Care Navigation — It&apos;s Free <ArrowIcon />
                </button>
                <button type="button" className="button-secondary" onClick={onRunDemo}>
                  <PlayIcon /> Watch Guided Demo
                </button>
              </div>
            </Reveal>
            <Reveal delay={220}>
              <p className="keyboard-hint">
                Press <kbd>⌘</kbd> + <kbd>K</kbd> or speak directly with your microphone
              </p>
            </Reveal>
            {allowProfileResume ? (
              <Reveal delay={250}>
                <button
                  type="button"
                  className="resume-profile-link"
                  onClick={() => {
                    setResumeOpen(true);
                    setResumeError(null);
                  }}
                >
                  Returning family? Resume a saved profile
                </button>
              </Reveal>
            ) : null}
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
            <h2 id="preview-title">Empathetic guidance.<br /><span>Clear next steps.</span></h2>
          </Reveal>

          <Reveal className="macbook-wrap" delay={100}>
            <div className="macbook-shadow" />
            <div className="mac-screen">
              <div className="mac-camera"><span /></div>
              <div className="mac-menubar">
                <div className="mac-brand"><span className="mini-mark">Z</span> Zenkai</div>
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
                <span className="local-badge"><span /> ILLUSTRATIVE DEMO</span>
              </div>
              <div className="browser-bar">
                <div className="traffic-lights" aria-hidden="true"><i /><i /><i /></div>
                <div className="browser-address"><span>⌑</span> zenkai.care/navigate</div>
                <span className="browser-menu" aria-hidden="true">•••</span>
              </div>
              <div className="preview-app">
                <aside className="preview-sidebar">
                  <div className="preview-side-brand"><span className="mini-mark">Z</span><strong>ZENKAI</strong></div>
                  <p className="side-label">CARE WORKSPACE</p>
                  <span className="side-link selected">◉ <span>New intake</span></span>
                  <span className="side-link">⌂ <span>Care pathways</span></span>
                  <span className="side-link">▤ <span>Referral summary</span></span>
                  <div className="privacy-note"><span>✦</span><div><strong>Sample scenario</strong><small>Fictional details</small></div></div>
                </aside>
                <div className="preview-content">
                  <div className="preview-content-top">
                    <div><small>CARE NAVIGATION / INTAKE</small><h3>{previewTab === "Intake" ? "A clear next step, together." : previewTab === "Providers" ? "Care options near Kothrud" : "A structured handoff"}</h3></div>
                    <span className="demo-status"><i /> SAMPLE CASE</span>
                  </div>
                  {previewTab === "Intake" ? (
                    <>
                      <div className="preview-message">
                        <span className="assistant-avatar">Z</span>
                        <p>I can help you explore care after your father&apos;s stroke. What kind of support would feel most helpful right now?</p>
                      </div>
                      <div className="case-card">
                        <div className="case-card-heading"><span>CARE SUMMARY</span><span className="case-tag">SAMPLE CASE</span></div>
                        <div className="case-details">
                          <div><small>CARE RECIPIENT</small><strong>76-year-old father</strong></div>
                          <div><small>LOCATION</small><strong>Kothrud, Pune · 411038</strong></div>
                          <div><small>CARE NEED</small><strong>Home nursing + Marathi physio</strong></div>
                          <div><small>MONTHLY BUDGET</small><strong>₹35,000</strong></div>
                        </div>
                        <div className="match-summary"><span className="match-check">✓</span><strong>3 illustrative sample listings</strong><small>Fictional demo data—not actual matches</small></div>
                      </div>
                    </>
                  ) : previewTab === "Providers" ? (
                    <div className="preview-provider-list">
                      {["Post-Stroke Home Nursing", "Geriatric Neuro-Rehab", "Marathi Physiotherapy"].map((service, index) => (
                        <article key={service}><span className="provider-number">0{index + 1}</span><div><strong>{service}</strong><small>Kothrud area · Sample listing · Marathi / Hindi / English</small></div><b>₹{index === 0 ? "24k+" : "900+"}</b></article>
                      ))}
                    </div>
                  ) : (
                    <div className="preview-referral">
                      <div className="referral-check">✓</div>
                      <h4>Referral summary ready</h4>
                      <p>Care needs, language preferences, location, and budget are gathered in one clear handoff.</p>
                      <span>SIMULATED REFERRAL · NO PROVIDER CONTACTED</span>
                    </div>
                  )}
                  <div className="preview-composer"><span>Tell Zenkai what matters most...</span><span className="composer-mic">◉</span><span className="composer-send">↑</span></div>
                </div>
              </div>
              <div className="mac-hinge" />
            </div>
            <div className="mac-base"><span /></div>
            <p className="preview-caption">Illustrative preview only. Listings are fictional and referrals are simulated.</p>
          </Reveal>
        </section>

        <section className="challenge-section" aria-labelledby="challenge-title">
          <div className="challenge-frame" />
          <div className="section-inner">
            <Reveal className="section-heading centered">
              <div className="section-pill"><i /> THE CHALLENGE <i /></div>
              <h2 id="challenge-title">Why Current Elder-Care<br /><span>Navigation Falls Short</span></h2>
              <p>Families deserve a clearer, calmer way to find the right support.</p>
            </Reveal>
            <div className="challenge-grid">
              {challenges.map((item, index) => (
                <Reveal key={item.title} delay={index * 100}>
                  <article className={`challenge-card tone-${item.tone}`}>
                    <div className="card-number"><span>0{index + 1}</span><i /></div>
                    <h3>{item.title}</h3>
                    <p>{item.description}</p>
                    <div className="stat-block"><strong>{item.stat}</strong><span>{item.label}</span></div>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section id="how-it-works" className="steps-section" aria-labelledby="steps-title">
          <div className="section-inner">
            <Reveal className="section-heading steps-heading">
              <div className="section-pill light"><i /> HOW IT WORKS</div>
              <h2 id="steps-title">Three Steps to<br /><span>an Informed Care Choice</span></h2>
              <p>From first conversation to a structured next step—without complicated forms.</p>
            </Reveal>
            <div className="steps-list">
              <div className="steps-rail" />
              {steps.map((step, index) => (
                <Reveal key={step.title} delay={index * 120}>
                  <article className={`step-card step-offset-${index}`}>
                    <span className="step-marker" style={{ backgroundColor: step.color }}>{`0${index + 1}`}</span>
                    <div className="step-copy"><h3>{step.title}</h3><p>{step.description}</p></div>
                    <span className="step-arrow"><ArrowIcon /></span>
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
              <div className="section-pill dark"><i /> INNOVATION <i /></div>
              <h2 id="innovation-title">What Makes Zenkai<br /><span>Different</span></h2>
              <p>Thoughtful technology for real-world family care decisions.</p>
            </Reveal>
            <div className="innovation-grid">
              {innovations.map((feature, index) => (
                <Reveal key={feature.title} delay={index * 70}>
                  <article className={`innovation-card accent-${feature.color}`}>
                    <div className="card-number"><span>0{index + 1}</span><i /></div>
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
              <div className="section-pill toolkit-pill"><i /> COMPLETE TOOLKIT</div>
              <h2 id="toolkit-title">Care-Navigation<br /><span>Tools</span></h2>
              <p>Every part of the journey, in one simple workspace.</p>
            </Reveal>
            <div className="toolkit-grid">
              {toolkit.map((item, index) => (
                <Reveal key={item} delay={index * 45} className={index === 0 || index === 7 ? "toolkit-featured" : ""}>
                  <article className={`toolkit-card toolkit-${index}`}>
                    <span className="toolkit-icon" aria-hidden="true">{["✦", "◉", "◔", "⌖", "文", "▤", "◫", "↗"][index]}</span>
                    <div><span className="toolkit-index">0{index + 1}</span><h3>{item}</h3></div>
                  </article>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        <section className="bottom-cta">
          <div className="cta-glow" aria-hidden="true" />
          <Reveal className="cta-content">
            <span className="cta-tag">Free for families <i /> Zero registration required</span>
            <h2>Ready to Find the<br />Right Care?</h2>
            <p>Start a guided voice or text consultation with Zenkai and match sample elder-care options in minutes.</p>
            <div className="hero-actions">
              <button type="button" className="button-primary cta-primary" onClick={onStartCare}>
                Launch Care Assistant <ArrowIcon />
              </button>
              <button type="button" className="button-secondary cta-secondary" onClick={onRunDemo}>
                <PlayIcon /> Run Live Demo
              </button>
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="footer-main">
          <div className="footer-brand">
            <a className="landing-brand" href="#home"><span className="brand-symbol">Z</span><span>Zenkai</span></a>
            <p>Elder-care navigation prototype with sample provider matching.</p>
          </div>
          <div className="footer-links">
            <h3>Explore</h3>
            <button type="button" onClick={onStartCare}>Care Navigator</button>
            <a href="#how-it-works">How It Works</a>
            <a href="#innovation">Capabilities</a>
            <button type="button" onClick={onRunDemo}>Guided Demo</button>
            <button type="button" onClick={onProviderApply}>Provider onboarding</button>
            <button type="button" onClick={onStaffPortal}>Staff portal</button>
            <a href="/privacy">Privacy Policy</a>
            <a href="/terms">Terms</a>
            <a href="/contact">Contact / Support</a>
          </div>
          <div className="footer-built">
            <h3>Built With</h3>
            <div className="built-tags">
              {["React 19", "Vite", "FastAPI", "PostgreSQL", "Ollama / Groq (configurable)", "Auth0", "Browser speech"].map((tag) => <span key={tag}>{tag}</span>)}
            </div>
          </div>
        </div>
        <div className="footer-bottom"><span>© 2026 Zenkai. AI-Powered Elder-Care Navigation System.</span><span>Review the data-use notice <i /> Use fictional details in evaluation</span></div>
      </footer>
      {resumeOpen ? (
        <div
          className="resume-dialog-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !resumeLoading) {
              closeResumeDialog();
            }
          }}
        >
          <section
            className="resume-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="resume-dialog-title"
          >
            <button
              type="button"
              className="resume-dialog-close"
              aria-label="Close"
              disabled={resumeLoading}
              onClick={closeResumeDialog}
            >
              ×
            </button>
            <p className="section-eyebrow">PRIVATE PROFILE ACCESS</p>
            <h2 id="resume-dialog-title">Resume your care profile</h2>
            <p>
              Verify the mobile number used when saving. Your previous conversation is not restored;
              only your saved care details are used to start a fresh visit.
            </p>
            <label>
              Indian mobile number
              <input
                autoComplete="tel"
                inputMode="tel"
                value={resumePhone}
                onChange={(event) => setResumePhone(event.target.value)}
                disabled={Boolean(resumeToken)}
                placeholder="+91 98765 43210"
              />
            </label>
            {profileDeleted ? (
              <>
                <p className="resume-dialog-message">{resumeMessage}</p>
                <button
                  type="button"
                  className="button-secondary"
                  onClick={closeResumeDialog}
                >
                  Done
                </button>
              </>
            ) : !resumeToken ? (
              <>
                <button
                  type="button"
                  className="button-primary"
                  onClick={() => void requestResumeCode()}
                  disabled={resumeLoading || resumePhone.trim().length < 10}
                >
                  Send verification code
                </button>
                {resumeMessage ? <p className="resume-dialog-message">{resumeMessage}</p> : null}
                {resumeMessage ? (
                  <label>
                    SMS verification code
                    <input
                      autoComplete="one-time-code"
                      inputMode="numeric"
                      maxLength={10}
                      value={resumeCode}
                      onChange={(event) => setResumeCode(event.target.value)}
                    />
                  </label>
                ) : null}
                {resumeMessage ? (
                  <button
                    type="button"
                    className="button-secondary"
                    onClick={() => void verifyResumeCode()}
                    disabled={resumeLoading || !resumeCode.trim()}
                  >
                    Verify and continue
                  </button>
                ) : null}
              </>
            ) : (
              <div className="saved-profile-options">
                {savedProfiles.map((profile) => (
                  <article key={profile.profile_id}>
                    <div>
                      <strong>
                        {profile.recipient_age ? `Age ${profile.recipient_age}` : "Care profile"}
                        {profile.city ? ` · ${profile.city}` : ""}
                      </strong>
                      <p>
                        {profile.care_types.join(", ") || "Care needs saved"}
                        {profile.postal_code ? ` · PIN ${profile.postal_code}` : ""}
                      </p>
                      <small>
                        Expires {new Date(profile.expires_at).toLocaleDateString("en-IN")}
                      </small>
                    </div>
                    <button
                      type="button"
                      className="button-primary"
                      disabled={resumeLoading}
                      onClick={() => void openSavedProfile(profile)}
                    >
                      Use profile
                    </button>
                  </article>
                ))}
                <button
                  type="button"
                  className="resume-delete-button"
                  disabled={resumeLoading}
                  onClick={() => void deleteSavedProfiles()}
                >
                  Delete saved profile data
                </button>
              </div>
            )}
            {resumeLoading ? <p role="status">Please wait…</p> : null}
            {resumeError ? <p className="resume-dialog-error" role="alert">{resumeError}</p> : null}
            <p className="resume-dialog-footnote">
              Saved profiles expire after 90 days. Each new visit asks for fresh consent before
              storing details, contacting you, or sharing information with a provider.
            </p>
          </section>
        </div>
      ) : null}
    </div>
  );
}

export default LandingPage;
