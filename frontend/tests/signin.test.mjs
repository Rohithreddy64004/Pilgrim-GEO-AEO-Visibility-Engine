import assert from "node:assert/strict";
import path from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

const frontendRoot = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
let vite;
let api;
let LandingPage;
let isPublicLandingRoute;
let verifiedTrendRows;
let resolvePublicDemoMode;
const originalFetch = globalThis.fetch;

before(async () => {
  vite = await createServer({
    root: frontendRoot,
    configFile: false,
    logLevel: "silent",
    server: { middlewareMode: true },
    appType: "custom",
  });
  api = await vite.ssrLoadModule("/src/api.ts");
  LandingPage = (await vite.ssrLoadModule("/src/LandingPage.tsx")).default;
  isPublicLandingRoute = (await vite.ssrLoadModule("/src/routing.ts")).isPublicLandingRoute;
  verifiedTrendRows = (await vite.ssrLoadModule("/src/pages.tsx")).verifiedTrendRows;
  resolvePublicDemoMode = (await vite.ssrLoadModule("/src/runtime.ts")).resolvePublicDemoMode;
});

after(async () => {
  globalThis.fetch = originalFetch;
  await vite?.close();
});

test("fetches only public read-only endpoints without authentication", async () => {
  const requests = [];
  globalThis.fetch = async (input, init) => {
    requests.push({
      path: new URL(String(input)).pathname,
      authorization: new Headers(init?.headers).get("Authorization"),
    });
    return new Response(JSON.stringify({}), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(api.fetchAppData(true));

  assert.deepEqual(requests.map((request) => request.path), [
    "/health",
    "/dashboard",
    "/questions",
    "/share-of-voice",
    "/content",
  ]);
  assert.ok(requests.every((request) => request.authorization === null));
});

test("local development performs authenticated check before public data requests", async () => {
  const requests = [];
  api.setApiCredentials("test-operator", "test-password");
  globalThis.fetch = async (input, init) => {
    const path = new URL(String(input)).pathname;
    requests.push({
      path,
      authorization: new Headers(init?.headers).get("Authorization"),
    });
    if (path === "/auth/check") {
      return new Response(JSON.stringify({ authenticated: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({}), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(api.fetchAppData(false));

  assert.deepEqual(requests.map((request) => request.path), [
    "/auth/check",
    "/health",
    "/dashboard",
    "/questions",
    "/share-of-voice",
    "/content",
  ]);
  assert.ok(requests.every((request) => request.authorization?.startsWith("Basic ")));
});

test("keeps the root and landing-page anchors public while dashboard hashes remain private", () => {
  assert.equal(isPublicLandingRoute("/", ""), true);
  assert.equal(isPublicLandingRoute("/", "#capabilities"), true);
  assert.equal(isPublicLandingRoute("/", "#/overview"), false);
  assert.equal(isPublicLandingRoute("/dashboard", ""), false);
});

test("renders a public product landing page with an operator dashboard CTA", () => {
  const markup = renderToStaticMarkup(
    createElement(LandingPage, { data: null, loading: false, error: null }),
  );

  assert.match(markup, /See how AI sees your brand\./);
  assert.match(markup, /href="\/#\/overview"/);
  assert.match(markup, /AUDIENCE INTELLIGENCE/);
  assert.match(markup, /AI SHARE OF VOICE/);
  assert.match(markup, /CONTENT OPPORTUNITIES/);
  assert.match(markup, /SOURCE TRANSPARENCY/);
  assert.match(markup, /Public demo · read-only/);
  assert.match(markup, /No persisted data/);
  assert.doesNotMatch(markup, /GEMINI_API_KEY|GROUNDSOCIAL_API_KEY|MONGODB_URI|\/api\//);
});

test("excludes legacy and incomplete SOV rows from verified trends", () => {
  const current = { run_id: "current-run" };
  const legacy = { run_id: null };
  const incomplete = { run_id: "partial-run" };
  const runs = [
    { run_id: "current-run", status: "completed" },
    { run_id: "partial-run", status: "partial" },
  ];

  assert.deepEqual(
    verifiedTrendRows([legacy, incomplete, current], runs),
    [current],
  );
});

test("defaults development to authenticated workspace and production to public demo", () => {
  assert.equal(resolvePublicDemoMode(false, undefined), false);
  assert.equal(resolvePublicDemoMode(false, "false"), false);
  assert.equal(resolvePublicDemoMode(false, "true"), true);
  assert.equal(resolvePublicDemoMode(true, "false"), true);
});
