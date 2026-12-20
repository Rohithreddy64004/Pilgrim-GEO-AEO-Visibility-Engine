const FEATURES = [
  {
    number: "01",
    title: "Audience intelligence",
    text: "Discover and organize the questions people ask about hair care, with frequency, recency, and source context kept together.",
    label: "Find the questions behind demand",
    tone: "sage",
  },
  {
    number: "02",
    title: "AI share of voice",
    text: "Compare how a configured AI model responds to a consistent buyer-question set, with mentions measured separately from citations.",
    label: "Measure model answers",
    tone: "blue",
  },
  {
    number: "03",
    title: "Content recommendations",
    text: "Turn source-backed questions into useful editorial starting points, with careful claims and clear evidence for review.",
    label: "Create with context",
    tone: "amber",
  },
  {
    number: "04",
    title: "Source quality & evidence",
    text: "Follow each signal to its original source. See what is verified, what is model-generated, and what the evidence cannot tell you.",
    label: "Keep provenance visible",
    tone: "plum",
  },
] as const;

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

function DashboardPreview() {
  return (
    <figure className="landing-preview">
      <div className="preview-window">
        <div className="preview-titlebar">
          <div className="preview-window-dots" aria-hidden="true"><i /><i /><i /></div>
          <span>INTELLIGENCE WORKSPACE</span>
          <span className="preview-window-tag">Illustrative</span>
        </div>
        <div className="preview-app">
          <aside className="preview-sidebar" aria-hidden="true">
            <div className="preview-mark"><i /><i /><i /></div>
            <span className="preview-nav-active"><i /> Overview</span>
            <span><i /> Audience signals</span>
            <span><i /> AI visibility</span>
            <span><i /> Content ideas</span>
            <span><i /> Source evidence</span>
            <div className="preview-sidebar-foot"><i /> Evidence-led workspace</div>
          </aside>
          <div className="preview-content">
            <div className="preview-heading">
              <span className="preview-overline">YOUR INTELLIGENCE WORKSPACE</span>
              <strong>Signals, made clearer.</strong>
              <span>Connect audience questions to AI answers and evidence.</span>
            </div>
            <div className="preview-overview-cards" aria-hidden="true">
              <div className="preview-stat-card">
                <span>DISCOVER</span>
                <i className="preview-spark preview-spark-green" />
                <b>Audience questions</b>
                <div className="preview-lines"><i /><i /><i /></div>
              </div>
              <div className="preview-stat-card">
                <span>COMPARE</span>
                <i className="preview-spark preview-spark-blue" />
                <b>AI answer visibility</b>
                <div className="preview-chart">
                  <i /><i /><i /><i /><i /><i /><i />
                </div>
              </div>
            </div>
            <div className="preview-evidence-card" aria-hidden="true">
              <div className="preview-evidence-title">
                <span>FOLLOW THE EVIDENCE</span>
                <i />
              </div>
              <div className="preview-evidence-row">
                <i className="preview-source-icon">Q</i>
                <span><b>Original question</b><i /></span>
                <em>Source linked</em>
              </div>
              <div className="preview-evidence-row">
                <i className="preview-source-icon preview-source-icon-soft">A</i>
                <span><b>Model answer</b><i /></span>
                <em>Experimental</em>
              </div>
            </div>
          </div>
        </div>
      </div>
      <figcaption>Illustrative interface preview · no live or customer metrics shown</figcaption>
    </figure>
  );
}

export default function LandingPage() {
  return (
    <main className="landing-page">
      <header className="landing-header">
        <div className="landing-header-inner">
          <BrandLockup />
          <nav className="landing-nav" aria-label="Landing page navigation">
            <a href="#capabilities">Capabilities</a>
            <a className="landing-nav-cta" href="/#/overview">Operator access <span aria-hidden="true">↗</span></a>
          </nav>
        </div>
      </header>

      <section className="landing-hero">
        <div className="landing-hero-inner">
          <div className="landing-hero-copy">
            <span className="landing-eyebrow"><i /> GEO & AEO INTELLIGENCE</span>
            <h1>Understand how AI search sees your brand.</h1>
            <p className="landing-hero-description">
              Connect real audience questions, AI-generated answers, and source-grounded content
              opportunities in one transparent workspace.
            </p>
            <div className="landing-actions">
              <a className="landing-primary-cta" href="/#/overview">
                Open Dashboard <span aria-hidden="true">↗</span>
              </a>
              <a className="landing-secondary-cta" href="#capabilities">
                Explore capabilities <span aria-hidden="true">↓</span>
              </a>
            </div>
            <div className="landing-assurance">
              <span><i /> Source-aware signals</span>
              <span><i /> Experimental AI measurement</span>
            </div>
          </div>
          <DashboardPreview />
        </div>
      </section>

      <section className="landing-principles" aria-label="Product principles">
        <div className="landing-principles-inner">
          <span>Built for a changing search landscape</span>
          <i aria-hidden="true" />
          <span>Evidence over assumption</span>
          <i aria-hidden="true" />
          <span>Clarity over vanity metrics</span>
        </div>
      </section>

      <section className="landing-capabilities" id="capabilities">
        <div className="landing-section-heading">
          <span className="landing-eyebrow">ONE WORKSPACE, FOUR SIGNALS</span>
          <h2>Understand the questions.<br />See the answers. Act with evidence.</h2>
          <p>
            A practical GEO intelligence workflow that keeps research, model output, and editorial
            recommendations distinct.
          </p>
        </div>
        <div className="landing-feature-grid">
          {FEATURES.map((feature) => (
            <article className={`landing-feature landing-feature-${feature.tone}`} key={feature.number}>
              <div className="landing-feature-top">
                <span className="landing-feature-number">{feature.number}</span>
                <span className="landing-feature-icon" aria-hidden="true">
                  {feature.number === "01" ? "⌕" : feature.number === "02" ? "◌" : feature.number === "03" ? "✳" : "↗"}
                </span>
              </div>
              <span className="landing-feature-label">{feature.label}</span>
              <h3>{feature.title}</h3>
              <p>{feature.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-transparency">
        <div className="landing-transparency-mark" aria-hidden="true">P</div>
        <div>
          <span className="landing-eyebrow">MEASURE WITH CONTEXT</span>
          <h2>AI answers are signals, not market share.</h2>
          <p>
            Results describe what a configured model said for a fixed set of questions. Source
            provenance stays visible, and model-generated recommendations are never presented as
            verified customer demand or real-world visibility.
          </p>
        </div>
        <a href="/#/overview" className="landing-text-link">
          Explore the workspace <span aria-hidden="true">↗</span>
        </a>
      </section>

      <section className="landing-final-cta">
        <div>
          <span className="landing-eyebrow">PILGRIM GEO INTELLIGENCE</span>
          <h2>Make your next search decision a more informed one.</h2>
        </div>
        <a className="landing-primary-cta landing-primary-cta-light" href="/#/overview">
          Open Dashboard <span aria-hidden="true">↗</span>
        </a>
      </section>

      <footer className="landing-footer">
        <BrandLockup />
        <span>Audience insight, AI visibility, and evidence in one place.</span>
        <a href="/#/overview">Operator dashboard</a>
      </footer>
    </main>
  );
}
