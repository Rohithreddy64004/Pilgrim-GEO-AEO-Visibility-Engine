import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  ApiError,
  fetchAppData,
  getApiBaseUrl,
  runPipeline,
  runShareOfVoice,
  setApiCredentials,
} from "./api";
import { NAV_ITEMS, PAGE_COPY, type PageKey } from "./pageConfig";
import {
  ContentPage,
  OverviewPage,
  PipelinePage,
  QuestionsPage,
  SourcesPage,
  VisibilityPage,
} from "./pages";
import LandingPage from "./LandingPage";
import { isPublicLandingRoute } from "./routing";
import { publicDemoMode } from "./runtime";
import type { AppData, PipelineRun, VisibilityRun } from "./types";

function pageFromHash(): PageKey {
  const page = window.location.hash.replace(/^#\/?/, "") as PageKey;
  return NAV_ITEMS.some((item) => item.key === page) ? page : "overview";
}

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    return `API returned ${error.status}: ${error.message}`;
  }
  if (error instanceof Error) return error.message;
  return "An unexpected error occurred while contacting the API.";
}

function App() {
  const [page, setPage] = useState<PageKey>(pageFromHash);
  const [isLandingPage, setIsLandingPage] = useState(() =>
    isPublicLandingRoute(window.location.pathname, window.location.hash),
  );
  const landingRouteRef = useRef(isLandingPage);
  const [data, setData] = useState<AppData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const authAttempted = useRef(false);
  const [showRunConfirmation, setShowRunConfirmation] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [manualRun, setManualRun] = useState<PipelineRun | null>(null);
  const requestLock = useRef(false);
  const visibilityRequestLock = useRef(false);
  const [isRunningVisibility, setIsRunningVisibility] = useState(false);
  const [visibilityRunError, setVisibilityRunError] = useState<string | null>(null);
  const [manualVisibilityRun, setManualVisibilityRun] = useState<VisibilityRun | null>(null);
  const connectionLabel = loadError
    ? data
      ? "Last refresh failed"
      : "API unavailable"
    : refreshing
      ? "Refreshing API data"
      : data?.health.status === "ok"
        ? publicDemoMode
          ? "Public API connected"
          : "Local API connected"
        : "API status unavailable";
  const liveDataLabel = loadError
    ? data
      ? "Showing last successful data"
      : "API unavailable"
    : refreshing
      ? "Refreshing API data"
      : data
        ? publicDemoMode
          ? "Public read-only data"
          : "Local development data"
        : "Connecting to API";

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const nextData = await fetchAppData(publicDemoMode);
      setData(nextData);
      setLoadError(null);
      setAuthRequired(false);
      setAuthError(null);
      if (authAttempted.current) setPassword("");
      authAttempted.current = false;
    } catch (error) {
      if (!publicDemoMode && error instanceof ApiError && error.status === 401) {
        setApiCredentials(null);
        setAuthRequired(true);
        setAuthError(
          authAttempted.current
            ? "The supplied credentials were not accepted."
            : "Sign in with your local backend operator account.",
        );
      } else if (!publicDemoMode && authAttempted.current) {
        setAuthRequired(true);
        setAuthError(errorText(error));
      } else {
        setLoadError(errorText(error));
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  const signIn = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    authAttempted.current = true;
    setApiCredentials(username, password);
    setAuthRequired(true);
    setAuthError(null);
    await refresh();
  };

  const signOut = () => {
    setApiCredentials(null);
    setData(null);
    setUsername("");
    setPassword("");
    setAuthRequired(true);
    setAuthError("You have signed out.");
  };

  useEffect(() => {
    void refresh();
    const onLocationChange = () => {
      const nextIsLandingPage = isPublicLandingRoute(
        window.location.pathname,
        window.location.hash,
      );
      const wasLandingPage = landingRouteRef.current;
      landingRouteRef.current = nextIsLandingPage;
      setIsLandingPage(nextIsLandingPage);
      if (!nextIsLandingPage) {
        setPage(pageFromHash());
        if (wasLandingPage) void refresh();
      }
    };
    window.addEventListener("hashchange", onLocationChange);
    window.addEventListener("popstate", onLocationChange);
    return () => {
      window.removeEventListener("hashchange", onLocationChange);
      window.removeEventListener("popstate", onLocationChange);
    };
  }, [refresh]);

  const navigate = (nextPage: PageKey) => {
    window.location.hash = `/${nextPage}`;
    setPage(nextPage);
  };

  const executePipeline = async () => {
    if (requestLock.current || isRunning) return;
    requestLock.current = true;
    setIsRunning(true);
    setRunError(null);
    setShowRunConfirmation(false);
    try {
      const result = await runPipeline();
      setManualRun(result);
      await refresh();
    } catch (error) {
      setRunError(errorText(error));
    } finally {
      requestLock.current = false;
      setIsRunning(false);
    }
  };

  const executeVisibilityEvaluation = async () => {
    if (visibilityRequestLock.current || isRunningVisibility) return;
    visibilityRequestLock.current = true;
    setIsRunningVisibility(true);
    setVisibilityRunError(null);
    try {
      const run = await runShareOfVoice();
      setManualVisibilityRun(run);
      await refresh();
    } catch (error) {
      setVisibilityRunError(errorText(error));
    } finally {
      visibilityRequestLock.current = false;
      setIsRunningVisibility(false);
    }
  };

  const copy = PAGE_COPY[page];

  if (isLandingPage) {
    return <LandingPage data={data} loading={loading} error={loadError} />;
  }

  if (!publicDemoMode && authRequired) {
    return (
      <main className="auth-page">
        <form className="auth-card" onSubmit={(event) => void signIn(event)}>
          <span className="eyebrow">Pilgrim GEO local development</span>
          <h1>Sign in</h1>
          <p>Use the backend operator account configured for this local environment.</p>
          <label>
            <span>Username</span>
            <input
              autoComplete="username"
              required
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </label>
          <label>
            <span>Password</span>
            <input
              autoComplete="current-password"
              type="password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          {authError && <p className="inline-error" role="alert">{authError}</p>}
          <button className="button button-primary" type="submit" disabled={refreshing}>
            {refreshing ? "Checking credentials…" : "Sign in"}
          </button>
          <small>
            Credentials remain in memory and are sent only to {getApiBaseUrl()}.
          </small>
        </form>
      </main>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand-lockup" href="#/overview" onClick={() => navigate("overview")}>
          <span className="brand-symbol" aria-hidden="true"><i /><i /><i /></span>
          <span className="brand-copy">
            <strong>pilgrim</strong>
            <small>GEO INTELLIGENCE</small>
          </span>
        </a>
        <div className="sidebar-divider" />
        <p className="nav-label">WORKSPACE</p>
        <nav className="primary-nav" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <button
              type="button"
              key={item.key}
              className={`nav-item ${page === item.key ? "nav-item-active" : ""}`}
              aria-current={page === item.key ? "page" : undefined}
              onClick={() => navigate(item.key)}
            >
              <span className="nav-glyph" aria-hidden="true">{item.glyph}</span>
              <span>{item.label}</span>
              {page === item.key && <span className="nav-indicator" aria-hidden="true" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-status">
            <span className={`connection-dot ${data?.health.status === "ok" && !loadError ? "connection-online" : ""}`} />
            <span>{connectionLabel}</span>
          </div>
          <span className="sidebar-version">
            {publicDemoMode ? "Public demo · read-only" : "Local development · authenticated"}
          </span>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Workspace</span><span className="breadcrumb-separator">/</span><strong>{copy.title}</strong>
          </div>
          <div className="topbar-actions">
            <span className={`live-indicator ${loadError ? "live-indicator-error" : ""}`}><i /> {liveDataLabel}</span>
            <button
              className="button button-quiet"
              type="button"
              onClick={() => void refresh()}
              disabled={refreshing}
              aria-label={refreshing ? "Refreshing dashboard data" : "Refresh dashboard data"}
            >
              <span className={refreshing ? "refresh-icon refresh-spinning" : "refresh-icon"} aria-hidden="true">↻</span>
              <span>{refreshing ? "Refreshing" : "Refresh"}</span>
            </button>
            {!publicDemoMode && (
              <button className="button button-quiet" type="button" onClick={signOut}>
                Sign out
              </button>
            )}
          </div>
        </header>

        <div className="content-area">
          <section className="page-heading">
            <div>
              <span className="eyebrow">{copy.eyebrow}</span>
              <h1>{copy.title}</h1>
              <p>{copy.description}</p>
            </div>
            <div className="heading-date">
              <span>Data mode</span>
              <strong>{data?.dashboard.data_mode || "Awaiting API"}</strong>
            </div>
          </section>

          {loadError && (
            <div className="error-banner" role="alert">
              <div>
                <strong>{data ? "Could not refresh data" : "Could not load API data"}</strong>
                <span>{loadError}</span>
              </div>
              <button type="button" className="button button-quiet" onClick={() => void refresh()}>Try again</button>
            </div>
          )}

          {loading && !data ? (
            <div className="loading-panel" role="status" aria-live="polite">
              <span className="loading-spinner" aria-hidden="true" />
              <strong>Connecting to the Pilgrim API</strong>
              <span>Loading persisted dashboard data…</span>
            </div>
          ) : data ? (
            <>
              {page === "overview" && <OverviewPage data={data} />}
              {page === "questions" && <QuestionsPage data={data} />}
              {page === "visibility" && (
                <VisibilityPage
                  rows={data.shareOfVoice}
                  note={data.dashboard.visibility_note}
                  runs={data.visibilityRuns}
                  publicDemoMode={publicDemoMode}
                  latestRun={manualVisibilityRun}
                  runEnabled={data.visibilityRunEnabled}
                  maxRequestAttempts={data.visibilityMaxRequestAttempts}
                  isRunning={isRunningVisibility}
                  runError={visibilityRunError}
                  onRun={executeVisibilityEvaluation}
                />
              )}
              {page === "content" && <ContentPage drafts={data.drafts} />}
              {page === "pipeline" && (
                <PipelinePage
                  data={data}
                  publicDemoMode={publicDemoMode}
                  latestRun={manualRun}
                  isRunning={isRunning}
                  runError={runError}
                  onRequestRun={() => setShowRunConfirmation(true)}
                />
              )}
              {page === "sources" && <SourcesPage data={data} />}
            </>
          ) : (
            <div className="loading-panel">
              <strong>Dashboard data is unavailable.</strong>
              <span>Connect the FastAPI backend to load persisted records.</span>
            </div>
          )}
        </div>
      </main>

      {!publicDemoMode && showRunConfirmation && (
        <div
          className="modal-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setShowRunConfirmation(false);
          }}
        >
          <section
            className="confirmation-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="run-confirm-title"
          >
            <span className="modal-mark" aria-hidden="true">!</span>
            <span className="eyebrow">External services</span>
            <h2 id="run-confirm-title">Run the full pipeline?</h2>
            <p>
              This invokes the configured source pipeline and may contact external
              services, incur usage, and update persisted records.
            </p>
            <div className="modal-actions">
              <button
                className="button button-quiet"
                type="button"
                autoFocus
                onClick={() => setShowRunConfirmation(false)}
              >
                Cancel
              </button>
              <button
                className="button button-primary"
                type="button"
                onClick={() => void executePipeline()}
              >
                Confirm and run
              </button>
            </div>
          </section>
        </div>
      )}

    </div>
  );
}

export default App;
