import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchAppData } from "./api";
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
import type { AppData } from "./types";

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
  const connectionLabel = loadError
    ? data
      ? "Last refresh failed"
      : "API unavailable"
    : refreshing
      ? "Refreshing API data"
      : data?.health.status === "ok"
        ? "Public API connected"
        : "API status unavailable";
  const liveDataLabel = loadError
    ? data
      ? "Showing last successful data"
      : "API unavailable"
    : refreshing
      ? "Refreshing API data"
      : data
        ? "Public read-only data"
        : "Connecting to API";

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const nextData = await fetchAppData();
      setData(nextData);
      setLoadError(null);
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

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

  const copy = PAGE_COPY[page];

  if (isLandingPage) {
    return <LandingPage data={data} loading={loading} error={loadError} />;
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
          <span className="sidebar-version">Public demo · read-only</span>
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
                />
              )}
              {page === "content" && <ContentPage drafts={data.drafts} />}
              {page === "pipeline" && <PipelinePage data={data} />}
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

    </div>
  );
}

export default App;
