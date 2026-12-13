import { getRuntimeConfig } from "./runtimeConfig";
import "./LegalPages.css";

const supportEmail =
  getRuntimeConfig().supportEmail ?? import.meta.env.VITE_SUPPORT_EMAIL ?? "";

function PageContent({ path }: { path: string }) {
  if (path === "/terms") {
    return (
      <>
        <p className="portal-kicker">TERMS OF USE</p>
        <h1>Terms of Use</h1>
        <p>
          This placeholder explains that Zenkai provides care-navigation information, not medical
          advice, diagnosis, emergency response, or a guarantee of provider availability.
        </p>
        <p>
          Before a production launch, replace this notice with terms reviewed for the operating
          organization and the jurisdictions where the service is offered.
        </p>
      </>
    );
  }

  if (path === "/contact") {
    return (
      <>
        <p className="portal-kicker">CONTACT & SUPPORT</p>
        <h1>Contact Zenkai</h1>
        <p>
          Contact support for account questions or help understanding the care-navigation
          workflow. Do not send medical records or emergency details by email.
        </p>
        {supportEmail ? (
          <a href={`mailto:${supportEmail}`}>{supportEmail}</a>
        ) : (
          <p>Support email is not configured for this deployment.</p>
        )}
      </>
    );
  }

  return (
    <>
      <p className="portal-kicker">PRIVACY</p>
      <h1>Privacy Policy</h1>
      <p>
        This placeholder describes how Zenkai may process account details, care requests, and
        consent choices. Actual processing, retention, and service providers depend on deployment
        configuration.
      </p>
      <p>
        Do not enter real personal or health information into the public evaluation demo. A
        production operator must publish a complete, reviewed privacy notice before accepting
        real users.
      </p>
    </>
  );
}

export default function LegalPages() {
  const path = ["/privacy", "/terms", "/contact"].includes(window.location.pathname)
    ? window.location.pathname
    : "/privacy";

  return (
    <main className="legal-page">
      <a className="legal-home-link" href="/">← Back to Zenkai</a>
      <article className="legal-card">
        <PageContent path={path} />
      </article>
    </main>
  );
}
