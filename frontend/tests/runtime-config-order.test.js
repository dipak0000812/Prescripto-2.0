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
