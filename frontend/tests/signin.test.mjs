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
});

after(async () => {
  api?.setApiCredentials(null);
  globalThis.fetch = originalFetch;
  await vite?.close();
});

test("coalesces duplicate unauthenticated checks from StrictMode effects", async () => {
  const requests = [];
  api.setApiCredentials("test-operator", "test-password");
  globalThis.fetch = async (input, init) => {
    requests.push({
      path: new URL(String(input)).pathname,
      authorization: new Headers(init?.headers).get("Authorization"),
    });
    await new Promise((resolve) => setTimeout(resolve, 5));
    return new Response(JSON.stringify({ detail: "Authentication required." }), {
      status: 401,
      headers: { "Content-Type": "application/json" },
    });
  };

  const results = await Promise.allSettled([
    api.fetchAppData(),
    api.fetchAppData(),
  ]);

  assert.deepEqual(results.map((result) => result.status), ["rejected", "rejected"]);
  assert.deepEqual(requests.map((request) => request.path), ["/auth/check"]);
  assert.ok(requests[0].authorization?.startsWith("Basic "));
});

test("does not fetch protected dashboard data until auth check succeeds", async () => {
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
    return new Response(JSON.stringify({ detail: "Authentication required." }), {
      status: 401,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(api.fetchAppData(), (error) => error.status === 401);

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
  const markup = renderToStaticMarkup(createElement(LandingPage));

  assert.match(markup, /Understand how AI search sees your brand\./);
  assert.match(markup, /href="\/#\/overview"/);
  assert.match(markup, /Audience intelligence/);
  assert.match(markup, /AI share of voice/);
  assert.match(markup, /Content recommendations/);
  assert.match(markup, /Source quality &amp; evidence/);
  assert.match(markup, /no live or customer metrics shown/);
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
