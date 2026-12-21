import { formatDate } from "./format";
import type { AppData } from "./types";

type LandingPageProps = {
  data: AppData | null;
  loading: boolean;
  error: string | null;
};

function BrandLockup() {
  return (
    <a className="landing-brand" href="/" aria-label="Pilgrim GEO Intelligence home">
      <span className="brand-symbol" aria-hidden="true"><i /><i /><i /></span>
      <span className="brand-copy">
        <strong>pilgrim</strong>
        <small>GEO INTELLIGENCE</small>
      </span>
    </a>
  );
}

function ProductShowcase() {
  return (
    <div className="product-showcase" aria-label="Illustrative animated beauty-tech product silhouette">
      <div className="product-glow" aria-hidden="true" />
      <div className="product-orbit product-orbit-one" aria-hidden="true" />
      <div className="product-orbit product-orbit-two" aria-hidden="true" />
      <div className="product-bottle" aria-hidden="true">
        <div className="product-cap" />
        <div className="product-neck" />
        <div className="product-body">
          <span className="product-mark">P</span>
          <span className="product-label">GEO INTELLIGENCE</span>
          <i />
        </div>
      </div>
      <span className="intelligence-label intelligence-label-one">
        <i /> Audience insights
      </span>
      <span className="intelligence-label intelligence-label-two">
        <i /> AI visibility
      </span>
      <span className="intelligence-label intelligence-label-three">
        <i /> Content opportunities
      </span>
      <small>Illustrative silhouette · not actual Pilgrim packaging</small>
    </div>
  );
}

function DashboardPreview({ data, loading, error }: LandingPageProps) {
  const sourceCount = data?.dashboard.source_count;
  const groupCount = data?.dashboard.question_group_count;
  const draftCount = data?.dashboard.content_draft_count;
  const latest = data?.dashboard.latest_share_of_voice[0];
  const status = loading
    ? "Loading persisted data"
    : error
      ? "Preview unavailable"
      : data
        ? "Actual persisted data"
        : "No persisted data";

  return (
    <section className="landing-preview-section" id="intelligence">
      <div className="landing-section-heading">
        <span className="landing-eyebrow">PUBLIC INTELLIGENCE PREVIEW</span>
        <h2>A clearer view of the evidence behind the dashboard.</h2>
        <p>
          This preview uses persisted application data only. It does not show invented live
          counters or model results.
        </p>
      </div>
      <div className="landing-dashboard-preview">
        <div className="preview-chrome">
          <div className="preview-window-dots" aria-hidden="true"><i /><i /><i /></div>
          <span>PILGRIM GEO INTELLIGENCE</span>
          <span className="preview-data-status">{status}</span>
        </div>
        {data ? (
          <div className="preview-dashboard-grid">
            <article>
              <span>PROVIDER RECORDS</span>
              <strong>{sourceCount ?? 0}</strong>
              <p>Persisted source records</p>
            </article>
            <article>
              <span>SELECTED QUESTIONS</span>
              <strong>{groupCount ?? 0}</strong>
              <p>Relevant groups from the current evidence set</p>
            </article>
            <article>
              <span>VERIFIED DRAFTS</span>
              <strong>{draftCount ?? 0}</strong>
              <p>Source-linked editorial drafts</p>
            </article>
            <article className="preview-evaluation">
              <span>LATEST PERSISTED EVALUATION</span>
              {latest ? (
                <>
                  <strong>{latest.model}</strong>
                  <p>{latest.total_questions} fixed questions · {formatDate(latest.run_date)}</p>
                </>
              ) : (
                <>
                  <strong>Unavailable</strong>
                  <p>No completed evaluation is currently persisted.</p>
                </>
              )}
            </article>
          </div>
        ) : (
          <div className="preview-empty">
            <strong>{loading ? "Loading persisted dashboard data…" : "Persisted preview unavailable"}</strong>
            <p>{error || "Open the dashboard to retry the public read-only API."}</p>
          </div>
        )}
      </div>
    </section>
  );
}

function AudienceSection({ data }: { data: AppData | null }) {
  const groups = data?.groups.slice(0, 3) || [];
  return (
    <section className="landing-content-section" id="audience">
      <div className="landing-section-heading landing-section-heading-left">
        <span className="landing-eyebrow">AUDIENCE INTELLIGENCE</span>
        <h2>Start with the questions people actually ask.</h2>
        <p>
          The current evidence set contains 20 processed provider records. Only 3 relevant
          groups are selected; 17 records are excluded by the documented scope rules.
        </p>
      </div>
      <div className="landing-question-grid">
        {groups.length > 0 ? groups.map((group, index) => (
          <article className="landing-question-card" key={group.group_id}>
            <span>0{index + 1}</span>
            <h3>{group.question}</h3>
            <p>{group.mentions} source record{group.mentions === 1 ? "" : "s"} · latest {formatDate(group.latest_date)}</p>
            {group.sources[0]?.source_url && (
              <a href={group.sources[0].source_url} target="_blank" rel="noreferrer">
                Open original source ↗
              </a>
            )}
          </article>
        )) : (
          <div className="landing-empty-card">
            No persisted question groups are available for the public preview.
          </div>
        )}
      </div>
    </section>
  );
}

function VisibilitySection({ data }: { data: AppData | null }) {
  const rows = data?.dashboard.latest_share_of_voice || [];
  return (
    <section className="landing-content-section landing-content-section-tint" id="visibility">
      <div className="landing-section-heading landing-section-heading-left">
        <span className="landing-eyebrow">AI SHARE OF VOICE</span>
        <h2>See how a model answers, without confusing mentions with citations.</h2>
        <p>
          The completed evaluation is model-generated evidence, not independently verified
          market share. Citation metadata is shown only when the SDK supplies it.
        </p>
      </div>
      {rows.length > 0 ? (
        <div className="landing-brand-grid">
          {rows.map((row) => (
            <article key={`${row.run_id}-${row.brand}`}>
              <span>{row.brand}</span>
              <strong>{row.answers_mentioning}/{row.total_questions}</strong>
              <small>
                {row.citation_evidence_status === "metadata_unavailable"
                  ? "Citation metadata unavailable"
                  : row.citation_evidence_status === "verified"
                    ? `${row.answers_citing_brand ?? 0} official citations`
                    : "Legacy citation evidence unverified"}
              </small>
            </article>
          ))}
        </div>
      ) : (
        <div className="landing-empty-card">
          No completed persisted evaluation is available for the public preview.
        </div>
      )}
    </section>
  );
}

function ContentSection({ data }: { data: AppData | null }) {
  const drafts = data?.drafts.slice(0, 3) || [];
  return (
    <section className="landing-content-section" id="content">
      <div className="landing-section-heading landing-section-heading-left">
        <span className="landing-eyebrow">CONTENT OPPORTUNITIES</span>
        <h2>Turn source-backed questions into careful editorial starting points.</h2>
        <p>
          These drafts are grounded in the existing source-linked evidence and remain labeled
          for editorial review.
        </p>
      </div>
      <div className="landing-draft-grid">
        {drafts.length > 0 ? drafts.map((draft, index) => (
          <article key={draft.file}>
            <span>0{index + 1}</span>
            <h3>{draft.file.replace(/\.md$/, "").replace(/-/g, " ")}</h3>
            <p>{draft.sources.length} original source link{draft.sources.length === 1 ? "" : "s"}</p>
            <a href="/#/content">Read in the dashboard ↗</a>
          </article>
        )) : (
          <div className="landing-empty-card">
            No verified drafts are available in the public preview.
          </div>
        )}
      </div>
    </section>
  );
}

function SourceSection({ data }: { data: AppData | null }) {
  return (
    <section className="landing-content-section landing-source-section" id="methodology">
      <div>
        <span className="landing-eyebrow">SOURCE TRANSPARENCY</span>
        <h2>Evidence stays visible.</h2>
        <p>
          Public records retain source URLs, provider IDs, dates, platform context, and exclusion
          reasons. The dashboard does not convert community questions into verified customer
          research.
        </p>
      </div>
      <div className="landing-source-facts">
        <span><strong>{data?.questionSourceCount ?? "—"}</strong> provider records processed</span>
        <span><strong>{data?.questionSelectedGroupCount ?? "—"}</strong> relevant groups selected</span>
        <span><strong>{data?.questionExcludedRecordCount ?? "—"}</strong> records excluded with reasons</span>
      </div>
    </section>
  );
}

function HowItWorks() {
  return (
    <section className="landing-how" id="how-it-works">
      <div className="landing-section-heading">
        <span className="landing-eyebrow">HOW IT WORKS</span>
        <h2>From source evidence to clearer editorial decisions.</h2>
      </div>
      <div className="landing-how-grid">
        <article><span>01</span><h3>Discover</h3><p>Collect permitted public questions and preserve their original evidence.</p></article>
        <article><span>02</span><h3>Understand</h3><p>Group, rank, and compare source-backed questions without inventing demand.</p></article>
        <article><span>03</span><h3>Act carefully</h3><p>Review model evidence and source-linked content opportunities before publication.</p></article>
      </div>
    </section>
  );
}

export default function LandingPage({ data, loading, error }: LandingPageProps) {
  return (
    <main className="landing-page">
      <header className="landing-header">
        <div className="landing-header-inner">
          <BrandLockup />
          <nav className="landing-nav" aria-label="Landing page navigation">
            <a href="#intelligence">Intelligence</a>
            <a href="#how-it-works">How it works</a>
            <a className="landing-nav-cta" href="/#/overview">
              Explore dashboard <span aria-hidden="true">↗</span>
            </a>
          </nav>
          <span className="landing-public-badge">Public demo · read-only</span>
        </div>
      </header>

      <section className="landing-hero">
        <div className="landing-hero-inner">
          <div className="landing-hero-copy">
            <span className="landing-eyebrow"><i /> PILGRIM GEO INTELLIGENCE</span>
            <h1>See how AI sees your brand.</h1>
            <p>
              Understand the questions people ask, discover content opportunities, and measure
              how your brand appears in AI-generated answers.
            </p>
            <div className="landing-actions">
              <a className="landing-primary-cta" href="/#/overview">
                Explore Intelligence <span aria-hidden="true">↗</span>
              </a>
              <a className="landing-secondary-cta" href="#how-it-works">
                How It Works <span aria-hidden="true">↓</span>
              </a>
            </div>
            <div className="landing-assurance">
              <span><i /> Public read-only demo</span>
              <span><i /> Source-aware evidence</span>
            </div>
          </div>
          <ProductShowcase />
        </div>
      </section>

      <DashboardPreview data={data} loading={loading} error={error} />
      <AudienceSection data={data} />
      <VisibilitySection data={data} />
      <ContentSection data={data} />
      <SourceSection data={data} />
      <HowItWorks />

      <section className="landing-final-cta">
        <div>
          <span className="landing-eyebrow">PUBLIC PRODUCT DEMO</span>
          <h2>Explore the public read-only intelligence workspace.</h2>
        </div>
        <a className="landing-primary-cta landing-primary-cta-light" href="/#/overview">
          Explore Intelligence <span aria-hidden="true">↗</span>
        </a>
      </section>

      <footer className="landing-footer">
        <BrandLockup />
        <span>Public read-only evidence workspace.</span>
        <a href="/#/overview">Open dashboard</a>
      </footer>
    </main>
  );
}
