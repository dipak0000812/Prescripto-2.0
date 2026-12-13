import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const frontendDirectory = new URL("../", import.meta.url);

test("runtime Auth0 configuration is available before AuthProvider initializes", async () => {
  const html = await readFile(new URL("index.html", frontendDirectory), "utf8");
  const authSource = await readFile(
    new URL("src/auth.tsx", frontendDirectory),
    "utf8",
  );
  const scriptTags = [...html.matchAll(/<script\b([^>]*)>/gi)].map((match) => ({
    attributes: match[1],
    offset: match.index,
  }));
  const runtimeConfigIndex = scriptTags.findIndex(({ attributes }) =>
    /\bsrc=["']\/runtime-config\.js["']/.test(attributes),
  );
  const appEntryIndex = scriptTags.findIndex(({ attributes }) =>
    /\bsrc=["']\/src\/main\.tsx["']/.test(attributes),
  );

  assert.notEqual(runtimeConfigIndex, -1, "runtime config script should be present");
  assert.notEqual(appEntryIndex, -1, "application module should be present");
  assert.ok(runtimeConfigIndex < appEntryIndex);
  assert.doesNotMatch(
    scriptTags[runtimeConfigIndex].attributes,
    /\btype\s*=\s*["']module["']|\basync\b|\bdefer\b/i,
    "runtime config must be a blocking classic script",
  );
  assert.match(authSource, /const runtimeConfig = getRuntimeConfig\(\);/);
  assert.match(
    authSource,
    /const auth0Configured = Boolean\(domain && clientId && audience\);/,
  );

  const context = { window: {} };
  let configAtAppInitialization;
  for (const [index] of scriptTags.entries()) {
    if (index === runtimeConfigIndex) {
      vm.runInNewContext(
        'window.__ZENKAI_CONFIG__ = { auth0Domain: "auth.example", auth0ClientId: "test-client", auth0Audience: "https://api.example" };',
        context,
      );
    }
    if (index === appEntryIndex) {
      configAtAppInitialization = context.window.__ZENKAI_CONFIG__;
    }
  }

  assert.deepEqual(
    {
      auth0Domain: configAtAppInitialization?.auth0Domain,
      auth0ClientId: configAtAppInitialization?.auth0ClientId,
      auth0Audience: configAtAppInitialization?.auth0Audience,
    },
    {
      auth0Domain: "auth.example",
      auth0ClientId: "test-client",
      auth0Audience: "https://api.example",
    },
  );
});

test("unconfigured Auth0 never supplies a local authenticated identity", async () => {
  const authContext = await readFile(
    new URL("src/authContext.ts", frontendDirectory),
    "utf8",
  );
  const authSource = await readFile(
    new URL("src/auth.tsx", frontendDirectory),
    "utf8",
  );

  assert.match(authContext, /authenticated:\s*false/);
  assert.match(authContext, /userName:\s*null/);
  assert.doesNotMatch(authContext, /import\.meta\.env\.DEV|Local development/);
  assert.match(authSource, /value=\{unconfiguredAuthSession\}/);
});

test("Auth0 owns persistent cache while app code has no local authentication flags", async () => {
  const authSource = await readFile(
    new URL("src/auth.tsx", frontendDirectory),
    "utf8",
  );
  const authContext = await readFile(
    new URL("src/authContext.ts", frontendDirectory),
    "utf8",
  );
  const apiSource = await readFile(
    new URL("src/api.ts", frontendDirectory),
    "utf8",
  );
  const appSource = await readFile(
    new URL("src/App.tsx", frontendDirectory),
    "utf8",
  );
  const landingSource = await readFile(
    new URL("src/LandingPage.tsx", frontendDirectory),
    "utf8",
  );
  const applicationSources = [
    authSource,
    authContext,
    apiSource,
    appSource,
    landingSource,
  ].join("\n");

  assert.doesNotMatch(
    applicationSources,
    /localStorage\.(?:getItem|setItem|removeItem)|zenkai_auth_state|persistAuthState|restoreAuthState/,
  );
  assert.match(authSource, /authenticated:\s*isAuthenticated/);
  assert.match(authSource, /cacheLocation="localstorage"/);
  assert.match(authSource, /useRefreshTokens/);
  assert.match(authSource, /loginWithRedirect\(\{/);
  assert.match(authSource, /logoutParams:\s*\{\s*returnTo:\s*window\.location\.origin/);
  assert.match(authSource, /appState:\s*\{\s*returnTo:/);
  assert.match(appSource, /portal === "provider" \|\| portal === "staff" \|\| portal === "patient" \|\| portal === "admin"/);
  assert.match(appSource, /params\.get\("workspace"\) !== "care"/);
  assert.match(appSource, /const portal = getInitialPortalPage\(\);[\s\S]*if \(portal\)/);
  assert.match(authSource, /onRedirectCallback/);
  assert.match(landingSource, /authLoading \? \(/);
  assert.match(landingSource, /showSignOut \? \(/);
  assert.match(landingSource, /Sign out/);
  assert.match(landingSource, />\s*Log in\s*</);
  assert.doesNotMatch(applicationSources, /loginWithPopup|auth0LoginWithPopup/);
  assert.match(apiSource, /if \(!token\)/);
  assert.match(apiSource, /headers\.set\("Authorization", `Bearer \$\{token\}`\)/);
  assert.match(apiSource, /allowAnonymous = false/);
  assert.match(apiSource, /else if \(!options\.allowAnonymous\)/);
});

test("legal routes and support links are available from the public landing page", async () => {
  const landingSource = await readFile(
    new URL("src/LandingPage.tsx", frontendDirectory),
    "utf8",
  );
  const legalSource = await readFile(
    new URL("src/LegalPages.tsx", frontendDirectory),
    "utf8",
  );

  assert.match(landingSource, /href=["']\/privacy["']/);
  assert.match(landingSource, /href=["']\/terms["']/);
  assert.match(landingSource, /href=["']\/contact["']/);
  assert.match(legalSource, /VITE_SUPPORT_EMAIL|supportEmail/);
});

test("patient can contact a verified provider and send a consented dashboard request", async () => {
  const appSource = await readFile(
    new URL("src/App.tsx", frontendDirectory),
    "utf8",
  );
  const apiSource = await readFile(
    new URL("src/api.ts", frontendDirectory),
    "utf8",
  );

  assert.match(appSource, /href=\{`mailto:\$\{match\.contact_email\}/);
  assert.match(appSource, /Email this provider directly/);
  assert.match(appSource, /handleConfirmReferral\(true\)/);
  assert.match(apiSource, /send_directly:\s*sendDirectly/);
});
