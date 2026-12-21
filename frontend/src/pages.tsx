import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import { downloadCsv } from "./api";
import { formatDate } from "./format";
import type {
  AppData,
  PipelineRun,
  QuestionGroup,
  ShareOfVoiceRow,
  VisibilityRun,
} from "./types";

function EmptyState({ title, children }: { title: string; children: string }) {
  return (
    <div className="empty-state">
      <span className="empty-state-mark" aria-hidden="true">—</span>
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}

function CsvDownloadButton({ path, label }: { path: string; label: string }) {
  const [error, setError] = useState<string | null>(null);
  const download = async () => {
    setError(null);
    try {
      await downloadCsv(path);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The export could not be downloaded.");
    }
  };
  return (
    <span>
      <button className="button button-quiet" type="button" onClick={() => void download()}>
        {label}
      </button>
      {error && <small className="inline-error" role="alert">{error}</small>}
    </span>
  );
}

function MetricCard({
  label,
  value,
  helper,
  tone = "sage",
}: {
  label: string;
  value: string | number;
  helper: string;
  tone?: "sage" | "amber" | "blue" | "plum";
}) {
  return (
    <article className={`metric-card metric-${tone}`}>
      <div className="metric-card-top">
        <span>{label}</span>
        <span className="metric-dot" aria-hidden="true" />
      </div>
      <strong>{value}</strong>
      <p>{helper}</p>
    </article>
  );
}

function StatusPill({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  const tone = ["completed", "ok", "healthy", "200"].includes(normalized)
    ? "success"
    : ["partial", "running", "configured"].includes(normalized)
      ? "warning"
      : "neutral";
  return <span className={`status-pill status-${tone}`}>{status}</span>;
}

function latestEvaluation(rows: ShareOfVoiceRow[]): ShareOfVoiceRow[] {
  if (rows.length === 0) return [];
  const sorted = [...rows].sort(
    (left, right) =>
      (right.evaluated_at || right.run_date).localeCompare(left.evaluated_at || left.run_date) ||
      right.model.localeCompare(left.model) ||
      right.question_set_version.localeCompare(left.question_set_version),
  );
  const latest = sorted[0];
  return rows.filter(
    (row) => latest.run_id
      ? row.run_id === latest.run_id
      : row.run_date === latest.run_date &&
        row.model === latest.model &&
        row.question_set_version === latest.question_set_version,
  );
}

function ShareBars({ rows }: { rows: ShareOfVoiceRow[] }) {
  const ordered = [...rows].sort(
    (left, right) =>
      right.share_percent - left.share_percent || left.brand.localeCompare(right.brand),
  );
  return (
    <div className="share-bars">
      {ordered.map((row) => (
        <div className="share-bar-row" key={`${row.brand}-${row.model}-${row.run_date}`}>
          <div className="share-bar-label">
            <span>{row.brand}</span>
            <strong>{row.share_percent.toFixed(1)}%</strong>
          </div>
          <div
            className="share-bar-track"
            role="img"
            aria-label={`${row.brand}: ${row.share_percent.toFixed(1)} percent of evaluated answers`}
          >
            <div className="share-bar-fill" style={{ width: `${Math.min(100, Math.max(0, row.share_percent))}%` }} />
          </div>
          <span className="share-bar-meta">
            {row.answers_mentioning} mentioned · {citationSummary(row)} · {row.total_questions} answers
          </span>
        </div>
      ))}
    </div>
  );
}

function citationSummary(row: ShareOfVoiceRow): string {
  if (row.citation_evidence_status === "verified") {
    return `${row.answers_citing_brand ?? 0} official sites cited`;
  }
  if (row.citation_evidence_status === "metadata_unavailable") {
    return "citation metadata unavailable";
  }
  return "legacy citation evidence unverified";
}

function LatestRunSummary({ run }: { run: PipelineRun | null }) {
  if (!run) {
    return (
      <div className="run-summary run-summary-empty">
        <span className="summary-icon" aria-hidden="true">01</span>
        <div>
          <span className="eyebrow">Latest pipeline execution</span>
          <h3>No execution recorded</h3>
          <p>Run history will appear here after the backend records an execution.</p>
        </div>
      </div>
    );
  }
  return (
    <div className="run-summary">
      <span className="summary-icon" aria-hidden="true">01</span>
      <div className="run-summary-main">
        <div className="run-title-line">
          <span className="eyebrow">Latest pipeline execution</span>
          <StatusPill status={run.status} />
        </div>
        <h3>{run.run_id}</h3>
        <p>
          Started {formatDate(run.started_at)} ·{" "}
          {run.display_label || `Source mode: ${run.source_mode || "not reported"}`}
        </p>
        {run.error && <p className="inline-error">{run.error}</p>}
        {run.warnings.length > 0 && (
          <ul className="compact-list">
            {run.warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        )}
      </div>
      <div className="run-result-counts">
        <span><strong>{run.sources_added}</strong> sources added</span>
        <span><strong>{run.question_groups}</strong> groups</span>
        <span><strong>{run.content_drafts}</strong> drafts</span>
      </div>
    </div>
  );
}

export function OverviewPage({ data }: { data: AppData }) {
  const latestRows = latestEvaluation(data.shareOfVoice);
  const pilgrimRow = latestRows.find((row) => row.brand.toLowerCase() === "pilgrim");
  const recentQuestions = [...data.groups]
    .sort((left, right) => right.mentions - left.mentions || right.latest_date.localeCompare(left.latest_date))
    .slice(0, 4);
  const newestSource = [...data.dashboard.source_provenance.recent_sources]
    .sort((left, right) => (right.fetched_at || "").localeCompare(left.fetched_at || ""))[0];

  return (
    <div className="page-stack">
      <section className="metrics-grid" aria-label="Key metrics">
        <MetricCard
          label="Verified source records"
          value={data.dashboard.source_count}
          helper={data.dashboard.source_count
            ? `Observed source: ${data.dashboard.data_mode || "not reported"}`
            : "No verified source records persisted"}
          tone="sage"
        />
        <MetricCard
          label="Question groups"
          value={data.dashboard.question_group_count}
          helper="Ranked from persisted source questions"
          tone="blue"
        />
        <MetricCard
          label="Pilgrim answer mentions"
          value={pilgrimRow ? `${pilgrimRow.answers_mentioning}/${pilgrimRow.total_questions}` : "—"}
          helper={pilgrimRow ? `Gemini · ${pilgrimRow.run_date}` : "No evaluation result available"}
          tone="plum"
        />
        <MetricCard
          label="Verified drafts"
          value={data.dashboard.content_draft_count}
          helper="Question- and source-validated"
          tone="amber"
        />
      </section>

      <section className="overview-grid">
        <div className="panel question-preview-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">Signal discovery</span>
              <h2>Priority questions</h2>
            </div>
            <span className="subtle-count">{data.groups.length} groups</span>
          </div>
          {recentQuestions.length === 0 ? (
            <EmptyState title="No source-backed questions yet">
              Questions appear after genuine public-source records have been persisted and grouped.
            </EmptyState>
          ) : (
            <div className="priority-list">
              {recentQuestions.map((group, index) => (
                <QuestionPreview key={group.group_id} group={group} index={index + 1} />
              ))}
            </div>
          )}
        </div>

        <div className="panel visibility-preview-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">Latest evaluation</span>
              <h2>AI answer mentions</h2>
            </div>
            <span className="model-tag">{latestRows[0]?.model || "No model data"}</span>
          </div>
          {latestRows.length === 0 ? (
            <EmptyState title="No evaluation results">
              The dashboard does not invent competitor measurements when a model evaluation is unavailable.
            </EmptyState>
          ) : (
            <>
              <ShareBars rows={latestRows} />
              <p className="panel-footnote">{data.dashboard.visibility_note}</p>
            </>
          )}
        </div>
      </section>

      <section className="overview-bottom-grid">
        <div className="panel freshness-panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">Source status</span>
              <h2>Data freshness</h2>
            </div>
            <StatusPill status={data.health.status} />
          </div>
          <div className="freshness-details">
            <div className="freshness-symbol" aria-hidden="true">
              {data.health.source_provider === "stackexchange" ? "SE" : "GS"}
            </div>
            <div>
              <strong>
                {data.dashboard.source_count > 0
                  ? `${data.dashboard.source_count} provider records persisted`
                  : "No verified provider records persisted"}
              </strong>
              <p>
                {newestSource?.fetched_at
                  ? `Most recent source response: ${formatDate(newestSource.fetched_at)}`
                  : "No source fetch timestamp is available."}
              </p>
            </div>
          </div>
          <div className="status-facts">
            <span>MongoDB mode <b>{data.health.storage_mode}</b></span>
            <span>{data.health.source_provider} source <b>{data.health.source_configured ? "configured" : "not configured"}</b></span>
            <span>Gemini key <b>{data.health.gemini_configured ? "configured" : "not configured"}</b></span>
          </div>
        </div>
        <LatestRunSummary run={data.dashboard.latest_run} />
      </section>
    </div>
  );
}

function QuestionPreview({ group, index }: { group: QuestionGroup; index: number }) {
  return (
    <div className="priority-item">
      <span className="priority-index">{String(index).padStart(2, "0")}</span>
      <div className="priority-copy">
        <strong>{group.question}</strong>
        <span>{group.mentions} mentions · latest {formatDate(group.latest_date)}</span>
      </div>
      <span className="priority-arrow" aria-hidden="true">↗</span>
    </div>
  );
}

export function QuestionsPage({ data }: { data: AppData }) {
  const groups = data.groups;
  const [query, setQuery] = useState("");
  const [platform, setPlatform] = useState("all");
  const [sortBy, setSortBy] = useState("rank");
  const platforms = useMemo(
    () => [...new Set(groups.flatMap((group) => group.sources.map((source) => source.platform)))].sort(),
    [groups],
  );
  const filtered = groups.filter((group) => {
    const matchesQuery =
      !query.trim() ||
      `${group.question} ${group.sources.map((source) => source.question).join(" ")}`
        .toLowerCase()
        .includes(query.trim().toLowerCase());
    const matchesPlatform =
      platform === "all" || group.sources.some((source) => source.platform === platform);
    return matchesQuery && matchesPlatform;
  }).sort((left, right) => {
    if (sortBy === "mentions") return right.mentions - left.mentions;
    if (sortBy === "latest") return right.latest_date.localeCompare(left.latest_date);
    return right.rank_score - left.rank_score;
  });

  return (
    <div className="page-stack">
      <div className="notice-banner notice-blue">
        <span className="notice-mark" aria-hidden="true">i</span>
        <p>
          <strong>{data.questionSourceCount} provider records processed.</strong>{" "}
          {data.questionSelectedGroupCount} selected relevant groups and{" "}
          {data.questionExcludedRecordCount} excluded records are shown separately.
          The top-30 requirement is not represented by synthetic questions.
        </p>
      </div>
      <section className="panel table-panel">
        <div className="table-toolbar">
          <div>
            <h2>Question groups</h2>
            <p>Original provider wording and source links are preserved below each grouped question.</p>
          </div>
          <CsvDownloadButton path="/exports/questions.csv" label="Download CSV" />
          <div className="filter-controls">
            <label className="search-field">
              <span className="sr-only">Search audience questions</span>
              <span aria-hidden="true">⌕</span>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search questions or sources"
              />
            </label>
            <label className="select-field">
              <span className="sr-only">Filter by platform</span>
              <select value={platform} onChange={(event) => setPlatform(event.target.value)}>
                <option value="all">All platforms</option>
                {platforms.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
            <label className="select-field">
              <span className="sr-only">Sort question groups</span>
              <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                <option value="rank">Ranked priority</option>
                <option value="mentions">Most mentions</option>
                <option value="latest">Latest date</option>
              </select>
            </label>
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState title={groups.length === 0 ? "No audience question groups" : "No matching questions"}>
            {groups.length === 0
              ? "There are no verified, persisted source questions to show. No sample questions are substituted."
              : "Adjust the search text or platform filter to see other groups."}
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Grouped question</th>
                  <th scope="col">Mentions</th>
                  <th scope="col">Latest date</th>
                  <th scope="col">Platforms</th>
                  <th scope="col">Sources</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((group) => (
                  <tr key={group.group_id}>
                    <td className="question-cell">
                      <strong>{group.question}</strong>
                      <details className="source-details">
                        <summary>View {group.sources.length} original {group.sources.length === 1 ? "question" : "questions"}</summary>
                        {group.sources.length === 0 ? (
                          <span className="muted">No original source detail was returned for this group.</span>
                        ) : (
                          <ul className="source-question-list">
                            {group.sources.map((source) => (
                              <li key={source.source_id}>
                                <span>{source.question || "Original question not provided"}</span>
                                <small className="source-meta">
                                  {source.platform} · published {formatDate(source.published_at)}
                                  {source.provider_id ? ` · provider ID ${source.provider_id}` : ""}
                                </small>
                                {(source.provenance.author_name || source.provenance.license_name) && (
                                  <small className="source-meta">
                                    {source.provenance.author_name
                                      ? `Attribution: ${source.provenance.author_name}`
                                      : ""}
                                    {source.provenance.license_name
                                      ? ` · ${source.provenance.license_name}`
                                      : ""}
                                  </small>
                                )}
                                {source.source_url && (
                                  <a href={source.source_url} target="_blank" rel="noreferrer">
                                    Open source <span className="sr-only">(opens in a new tab)</span>
                                  </a>
                                )}
                              </li>
                            ))}
                          </ul>
                        )}
                      </details>
                      <details className="source-details">
                        <summary>View grouping evidence</summary>
                        <div className="grouping-evidence">
                          <span>
                            {group.confidence === null
                              ? "Confidence not applicable to a single-source group"
                              : `${Math.round(group.confidence * 100)}% ${group.grouping_method} similarity`}
                          </span>
                          {group.question_variations.length > 0 && (
                            <ul className="source-question-list">
                              {group.question_variations.map((variation) => (
                                <li key={variation}>{variation}</li>
                              ))}
                            </ul>
                          )}
                          {group.grouping_evidence.length > 0 && (
                            <ul className="source-question-list">
                              {group.grouping_evidence.map((evidence) => (
                                <li key={evidence}>{evidence}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </details>
                    </td>
                    <td><span className="mention-count">{group.mentions}</span></td>
                    <td>{formatDate(group.latest_date)}</td>
                    <td>
                      <div className="tag-row">
                        {Object.entries(group.platform_distribution).map(([item, count]) => (
                          <span className="data-tag" key={item}>{item} · {count}</span>
                        ))}
                        {Object.keys(group.platform_distribution).length === 0 && (
                          group.sources.length > 0
                            ? [...new Set(group.sources.map((source) => source.platform))].map((item) => (
                                <span className="data-tag" key={item}>{item}</span>
                              ))
                            : <span className="muted">Unavailable</span>
                        )}
                      </div>
                    </td>
                    <td>
                      <div className="source-link-list">
                        {group.sources.filter((source) => source.source_url).map((source) => (
                          <a
                            key={source.source_id}
                            href={source.source_url}
                            target="_blank"
                            rel="noreferrer"
                            aria-label={`Open source for ${source.question || group.question}`}
                          >
                            ↗
                          </a>
                        ))}
                        {group.sources.every((source) => !source.source_url) && (
                          <span className="muted">No URL</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="table-footer">
          Showing {filtered.length} of {groups.length} persisted groups. Source records come from the configured provider response.
        </div>
      </section>
      <section className="panel table-panel">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">Scope and evidence</span>
            <h2>Excluded source records</h2>
          </div>
          <span className="subtle-count">{data.questionExclusions.length} records</span>
        </div>
        {data.questionExclusions.length === 0 ? (
          <EmptyState title="No exclusions recorded">
            Exclusion provenance appears here when source records are rejected by the current scope rules.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Original source question</th>
                  <th scope="col">Site / date</th>
                  <th scope="col">Exclusion reason</th>
                  <th scope="col">Rule version</th>
                </tr>
              </thead>
              <tbody>
                {data.questionExclusions.map((exclusion) => (
                  <tr key={exclusion.exclusion_id}>
                    <td className="question-cell">
                      <strong>{exclusion.original_title}</strong>
                      {exclusion.source_url && (
                        <a
                          href={exclusion.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="table-source-link"
                        >
                          Open original source ↗
                        </a>
                      )}
                      <small className="source-meta">
                        Source ID {exclusion.source_id}
                        {exclusion.provider_id ? ` · Provider ID ${exclusion.provider_id}` : ""}
                      </small>
                    </td>
                    <td>
                      {exclusion.site || "Site unavailable"}
                      <small className="muted block">{formatDate(exclusion.published_at)}</small>
                    </td>
                    <td>{exclusion.reason}</td>
                    <td><span className="data-tag">{exclusion.rule_version}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function evaluationKey(row: ShareOfVoiceRow): string {
  return row.run_id
    ? `${row.run_date} · ${row.model} · ${row.question_set_version} · ${row.run_id.slice(0, 8)}`
    : `${row.run_date} · ${row.model} · ${row.question_set_version}`;
}

const TREND_COLORS = ["#34724f", "#77947d", "#8b77a0", "#bf8e4d", "#5687a2", "#b36962"];

export function verifiedTrendRows(
  rows: ShareOfVoiceRow[],
  runs: VisibilityRun[],
): ShareOfVoiceRow[] {
  const completedRunIds = new Set(
    runs.filter((run) => run.status === "completed").map((run) => run.run_id),
  );
  return rows.filter(
    (row) => row.run_id !== null && completedRunIds.has(row.run_id),
  );
}

function HistoricalTrend({
  rows,
  runs,
}: {
  rows: ShareOfVoiceRow[];
  runs: VisibilityRun[];
}) {
  const verifiedRows = verifiedTrendRows(rows, runs);
  const seriesOptions = useMemo(() => {
    const series = new Map<string, { model: string; version: string }>();
    for (const row of verifiedRows) {
      const key = `${row.model}::${row.question_set_version}`;
      series.set(key, { model: row.model, version: row.question_set_version });
    }
    return [...series.entries()];
  }, [verifiedRows]);
  const [selectedSeries, setSelectedSeries] = useState("");
  const activeKey = seriesOptions.some(([key]) => key === selectedSeries)
    ? selectedSeries
    : seriesOptions[0]?.[0] || "";
  const [model, version] = activeKey.split("::");
  const seriesRows = verifiedRows.filter(
    (row) => row.model === model && row.question_set_version === version,
  );
  const brands = [...new Set(seriesRows.map((row) => row.brand))].sort();
  const evaluationsById = new Map<string, {
    label: string;
    timestamp: string;
    rows: Map<string, ShareOfVoiceRow>;
  }>();
  for (const row of seriesRows) {
    const id = row.run_id || `${row.run_date}::${row.model}::${row.question_set_version}`;
    const timestamp = row.evaluated_at || row.run_date;
    const evaluation = evaluationsById.get(id) || {
      label: row.run_date,
      timestamp,
      rows: new Map<string, ShareOfVoiceRow>(),
    };
    evaluation.rows.set(row.brand, row);
    evaluationsById.set(id, evaluation);
  }
  const evaluations = [...evaluationsById.values()].sort(
    (left, right) => left.timestamp.localeCompare(right.timestamp),
  );
  const completeCoverage = evaluations.every((evaluation) => evaluation.rows.size === brands.length);
  const canChart = evaluations.length > 1 && completeCoverage;
  const width = 800;
  const height = 250;
  const left = 44;
  const right = 18;
  const top = 14;
  const bottom = 40;
  const chartWidth = width - left - right;
  const chartHeight = height - top - bottom;
  const x = (index: number) => left + (index / Math.max(1, evaluations.length - 1)) * chartWidth;
  const y = (percentage: number) => top + ((100 - Math.min(100, Math.max(0, percentage))) / 100) * chartHeight;
  const dateLabelStride = Math.max(1, Math.ceil(evaluations.length / 8));

  return (
    <section className="panel trend-panel">
      <div className="panel-heading panel-heading-wrap">
        <div>
          <span className="eyebrow">Verified answer-mention trend</span>
          <h2>Answer mentions over time</h2>
          <p className="panel-description">
            Only completed visibility runs with per-question evidence are charted.
            Citation metadata is shown separately and is never inferred from answer text.
          </p>
        </div>
        {seriesOptions.length > 1 && (
          <label className="select-field evaluation-select">
            <span className="sr-only">Choose a model and question set for the trend</span>
            <select value={activeKey} onChange={(event) => setSelectedSeries(event.target.value)}>
              {seriesOptions.map(([key, option]) => (
                <option key={key} value={key}>{option.model} · {option.version}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {!canChart ? (
        <EmptyState title={evaluations.length < 2 ? "Not enough history to chart" : "Trend data is incomplete"}>
          {evaluations.length < 2
            ? "At least two persisted evaluation runs are required. No trend values are estimated."
            : "The selected model and question set do not have a complete brand set for every run."}
        </EmptyState>
      ) : (
        <>
          <div className="trend-chart-scroll">
            <svg
              className="trend-chart"
              viewBox={`0 0 ${width} ${height}`}
              role="img"
              aria-label={`Historical share of voice for ${brands.join(", ")} across ${evaluations.length} evaluation runs`}
            >
              {[0, 25, 50, 75, 100].map((tick) => (
                <g key={tick}>
                  <line x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} className="trend-grid-line" />
                  <text x={left - 10} y={y(tick) + 3} textAnchor="end" className="trend-axis-label">{tick}%</text>
                </g>
              ))}
              {evaluations.map((evaluation, index) => {
                if (index % dateLabelStride !== 0 && index !== evaluations.length - 1) return null;
                return (
                  <text key={`${evaluation.label}-${evaluation.timestamp}`} x={x(index)} y={height - 12} textAnchor="middle" className="trend-axis-label">
                    {evaluation.label}
                  </text>
                );
              })}
              {brands.map((brand, brandIndex) => {
                const points = evaluations.map((evaluation, dateIndex) => {
                  const row = evaluation.rows.get(brand);
                  return row ? `${x(dateIndex)},${y(row.share_percent)}` : "";
                }).filter(Boolean).join(" ");
                return (
                  <g key={brand}>
                    <polyline
                      points={points}
                      fill="none"
                      stroke={TREND_COLORS[brandIndex % TREND_COLORS.length]}
                      strokeWidth="2.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    {evaluations.map((evaluation, dateIndex) => {
                      const row = evaluation.rows.get(brand);
                      return row ? (
                        <circle
                          key={`${evaluation.label}-${evaluation.timestamp}`}
                          cx={x(dateIndex)}
                          cy={y(row.share_percent)}
                          r="4"
                          fill={TREND_COLORS[brandIndex % TREND_COLORS.length]}
                        />
                      ) : null;
                    })}
                  </g>
                );
              })}
            </svg>
          </div>
          <div className="trend-legend">
            {brands.map((brand, index) => (
              <span key={brand}><i style={{ backgroundColor: TREND_COLORS[index % TREND_COLORS.length] }} />{brand}</span>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

export function VisibilityPage({
  rows,
  note,
  runs,
  publicDemoMode,
  latestRun,
  runEnabled,
  maxRequestAttempts,
  isRunning,
  runError,
  onRun,
}: {
  rows: ShareOfVoiceRow[];
  note: string;
  runs: VisibilityRun[];
  publicDemoMode: boolean;
  latestRun: VisibilityRun | null;
  runEnabled: boolean;
  maxRequestAttempts: number;
  isRunning: boolean;
  runError: string | null;
  onRun: () => void;
}) {
  const [showRunConfirmation, setShowRunConfirmation] = useState(false);
  const evaluations = useMemo(() => {
    const unique = new Map<string, ShareOfVoiceRow>();
    for (const row of rows) unique.set(evaluationKey(row), row);
    return [...unique.entries()]
      .sort((left, right) =>
        (right[1].evaluated_at || right[1].run_date).localeCompare(
          left[1].evaluated_at || left[1].run_date,
        ),
      )
      .map(([key]) => key);
  }, [rows]);
  const [selectedEvaluation, setSelectedEvaluation] = useState("");
  const latestKey = evaluations[0] || "";
  const activeKey = evaluations.includes(selectedEvaluation) ? selectedEvaluation : latestKey;
  const activeRows = rows.filter((row) => evaluationKey(row) === activeKey);
  const history = [...rows].sort(
    (left, right) =>
      (right.evaluated_at || right.run_date).localeCompare(
        left.evaluated_at || left.run_date,
      ) ||
      left.model.localeCompare(right.model) ||
      left.brand.localeCompare(right.brand),
  );
  const latestAttempt = latestRun || runs[0] || null;

  return (
    <div className="page-stack">
      <div className="notice-banner notice-blue">
        <span className="notice-mark" aria-hidden="true">i</span>
        <p><strong>Model-generated recommendations, not market share.</strong> These values count brand mentions in Gemini answers to the versioned buyer-question set; they do not represent verified sales, popularity, or real-world market visibility.</p>
      </div>
      <section className="panel visibility-panel">
        <div className="panel-heading panel-heading-wrap">
          <div>
            <span className="eyebrow">Isolated measurement</span>
            <h2>
              {publicDemoMode
                ? "Latest fixed buyer-question evidence"
                : "Run the fixed buyer-question set"}
            </h2>
            <p className="panel-description">
              {publicDemoMode
                ? "This public demo is read-only. It displays the completed persisted evaluation and does not call Gemini or update records."
                : "This action calls Gemini only. It does not ingest sources, update question groups, or generate drafts."}
            </p>
          </div>
          {!publicDemoMode && (
            <button
              className="button button-primary"
              type="button"
              disabled={!runEnabled || isRunning}
              onClick={() => setShowRunConfirmation(true)}
            >
              {isRunning ? "Measuring…" : "Run SOV measurement"}
            </button>
          )}
        </div>
        {!publicDemoMode && !runEnabled && (
          <p className="panel-footnote">
            Measurement is disabled. It requires `ALLOW_METERED_OPERATIONS=true`,
            `ALLOW_SOV_EVALUATION=true`, and a configured Gemini API key.
          </p>
        )}
        {!publicDemoMode && runError && (
          <p className="inline-error" role="alert">{runError}</p>
        )}
        {latestAttempt ? (
          <div className="run-summary">
            <div className="run-summary-main">
              <div className="run-title-line">
                <span className="eyebrow">Most recent attempt</span>
                <StatusPill status={latestAttempt.status} />
              </div>
              <h3>{latestAttempt.model} · {latestAttempt.question_set_version}</h3>
              <p>
                Started {formatDate(latestAttempt.started_at)} · {latestAttempt.successful_questions}/
                {latestAttempt.expected_questions} successful answers
              </p>
              {latestAttempt.status !== "completed" && (
                <p className="panel-footnote">
                  This attempt did not produce a complete aggregate. Historical charts below show
                  persisted complete evaluations only.
                </p>
              )}
            </div>
            <div className="run-result-counts">
              <span><strong>{latestAttempt.failed_questions}</strong> failed</span>
              <span><strong>{latestAttempt.empty_questions}</strong> empty</span>
              <span><strong>{latestAttempt.refused_questions}</strong> refused</span>
              <span><strong>{latestAttempt.incomplete_questions}</strong> incomplete</span>
            </div>
          </div>
        ) : (
          <EmptyState title="No measurement attempts recorded">
            Failed and incomplete attempts will also appear here; they are not converted into zero-mention results.
          </EmptyState>
        )}
        {latestAttempt && latestAttempt.question_results.length > 0 && (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Question</th>
                  <th scope="col">Answer status</th>
                  <th scope="col">Brands mentioned</th>
                  <th scope="col">Citation evidence</th>
                </tr>
              </thead>
              <tbody>
                {latestAttempt.question_results.map((result) => (
                  <tr key={`${latestAttempt.run_id}-${result.question_index}`}>
                    <td>
                      <span className="data-tag">{result.question_id}</span>
                      <strong>{result.question}</strong>
                    </td>
                    <td><StatusPill status={result.answer_status} /></td>
                    <td>
                      {result.brands_mentioned.length
                        ? result.brands_mentioned.join(", ")
                        : "—"}
                      {result.brands_mentioned.map((brand) =>
                        result.brand_mention_evidence[brand]?.map((snippet) => (
                          <small className="muted block" key={`${brand}-${snippet}`}>
                            {brand}: {snippet}
                          </small>
                        )),
                      )}
                    </td>
                    <td>
                      {result.citation_status}
                      {result.citation_domains.length > 0 && (
                        <small className="muted block">
                          Domains: {result.citation_domains.join(", ")}
                        </small>
                      )}
                      {result.grounding_sources.map((source) => (
                        <div key={source.url}>
                          <a href={source.url} target="_blank" rel="noreferrer">
                            {source.title || source.url}
                          </a>
                        </div>
                      ))}
                      {result.answer_urls.length > 0 && (
                        <small>Answer text URLs only: {result.answer_urls.join(", ")}</small>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="filter-controls">
          <CsvDownloadButton
            path="/exports/share-of-voice-evidence.csv"
            label="Download detailed evidence"
          />
        </div>
      </section>
      <section className="panel visibility-panel">
        <div className="panel-heading panel-heading-wrap">
          <div>
            <span className="eyebrow">Evaluation comparison</span>
            <h2>Brand mentions in AI answers</h2>
            <p className="panel-description">A brand can appear in the same answer as another brand; percentages are independently calculated against evaluated answers.</p>
          </div>
          {evaluations.length > 0 && (
            <label className="select-field evaluation-select">
              <span className="sr-only">Choose an evaluation</span>
              <select value={activeKey} onChange={(event) => setSelectedEvaluation(event.target.value)}>
                {evaluations.map((key) => <option value={key} key={key}>{key}</option>)}
              </select>
            </label>
          )}
        </div>
        {activeRows.length === 0 ? (
          <EmptyState title="No actual evaluation data">
            Competitor results are not generated or filled in for display. A real model run is required before comparison can be shown.
          </EmptyState>
        ) : (
          <ShareBars rows={activeRows} />
        )}
      </section>

      <HistoricalTrend rows={rows} runs={runs} />

      <section className="panel table-panel">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">Evaluation history</span>
            <h2>Recorded measurements</h2>
          </div>
          <div className="filter-controls">
            <span className="subtle-count">{rows.length} rows</span>
            <CsvDownloadButton path="/exports/share-of-voice.csv" label="Download CSV" />
          </div>
        </div>
        {history.length === 0 ? (
          <EmptyState title="No historical measurements">
            Historical comparisons become available after real model evaluation records are persisted.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col">Run date</th>
                  <th scope="col">Model</th>
                  <th scope="col">Brand</th>
                  <th scope="col">Answers mentioning</th>
                  <th scope="col">Answers citing</th>
                  <th scope="col">Share</th>
                  <th scope="col">Question set</th>
                </tr>
              </thead>
              <tbody>
                {history.map((row, index) => (
                  <tr key={`${evaluationKey(row)}-${row.brand}-${index}`}>
                    <td>
                      <strong>
                        {row.run_id
                          ? row.run_id === latestAttempt?.run_id
                            ? "Latest run"
                            : "Historical run"
                          : "Legacy row (run ID unavailable)"}
                      </strong>
                      {row.run_id && (
                        <small className="muted block">{row.run_id}</small>
                      )}
                    </td>
                    <td>{formatDate(row.run_date)}</td>
                    <td>{row.model}</td>
                    <td><strong>{row.brand}</strong></td>
                    <td>{row.answers_mentioning} / {row.total_questions}</td>
                    <td>
                      {row.citation_evidence_status === "verified"
                        ? `${row.answers_citing_brand} / ${row.total_questions}`
                        : citationSummary(row)}
                    </td>
                    <td>{row.share_percent.toFixed(1)}%</td>
                    <td>{row.question_set_version}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="panel-footnote">{note}</p>
      </section>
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
            aria-labelledby="visibility-run-confirm-title"
          >
            <span className="modal-mark" aria-hidden="true">!</span>
            <span className="eyebrow">Gemini API usage</span>
            <h2 id="visibility-run-confirm-title">Run one SOV measurement?</h2>
            <p>
              This sends the fixed {latestAttempt?.expected_questions || 8}-question set
              to the configured model. Up to {maxRequestAttempts} request attempts may
              be made. The run is stored as a separate historical record.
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
                onClick={() => {
                  setShowRunConfirmation(false);
                  onRun();
                }}
              >
                Confirm measurement
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

export function ContentPage({ drafts }: { drafts: AppData["drafts"] }) {
  return (
    <div className="page-stack">
      <div className="notice-banner notice-sage">
        <span className="notice-mark" aria-hidden="true">✓</span>
        <p>Drafts are filtered by the backend against persisted question groups and actual provider source URLs. Review carefully before publishing.</p>
      </div>
      {drafts.length === 0 ? (
        <section className="panel">
          <EmptyState title="No verified drafts available">
            Content is not created to fill this page. Drafts appear only when generated from a persisted source-backed question group and linked to its real source URLs.
          </EmptyState>
        </section>
      ) : (
        <div className="draft-grid">
          {drafts.map((draft, index) => (
            <article className="panel draft-card" key={draft.file}>
              <div className="draft-card-top">
                <span className="draft-number">0{index + 1}</span>
                <span className="data-tag">{draft.file}</span>
              </div>
              <div className="markdown-body">
                <ReactMarkdown>{draft.content}</ReactMarkdown>
              </div>
              <div className="draft-sources">
                <span className="eyebrow">Verified source references</span>
                <ul>
                  {draft.sources.map((source) => (
                    <li key={source}>
                      <a href={source} target="_blank" rel="noreferrer">{source}</a>
                    </li>
                  ))}
                </ul>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

export function PipelinePage({
  data,
  publicDemoMode,
  latestRun,
  isRunning,
  runError,
  onRequestRun,
}: {
  data: AppData;
  publicDemoMode: boolean;
  latestRun: PipelineRun | null;
  isRunning: boolean;
  runError: string | null;
  onRequestRun: () => void;
}) {
  const run = latestRun || data.dashboard.latest_run;
  const scheduler = data.dashboard.scheduler_health;
  return (
    <div className="page-stack">
      <div className="notice-banner notice-amber">
        <span className="notice-mark" aria-hidden="true">!</span>
        <p>
          <strong>
            {publicDemoMode ? "Public read-only demo." : "Local development workspace."}
          </strong>{" "}
          {publicDemoMode
            ? "Collection, pipeline execution, and administrative controls are disabled. This page displays persisted history only."
            : "Authorized pipeline controls are available, but metered operations remain gated by backend configuration."}
        </p>
      </div>
      <section className="pipeline-layout">
        <article className="panel pipeline-action">
          <span className="eyebrow">
            {publicDemoMode ? "Public demo" : "Local development"}
          </span>
          <h2>
            {publicDemoMode ? "Read-only pipeline history" : "Run the supported pipeline"}
          </h2>
          <p>
            {publicDemoMode
              ? "Collection, pipeline execution, and administrative controls are disabled in this public experience. Persisted history and source evidence remain visible."
              : "Run the configured ingestion and processing workflow only when metered operations are explicitly enabled."}
          </p>
          {publicDemoMode ? (
            <span className="status-pill status-warning">Read-only public demo</span>
          ) : (
            <>
              <button
                className="button button-primary"
                type="button"
                disabled={isRunning || !data.health.metered_operations_enabled}
                onClick={onRequestRun}
              >
                {isRunning
                  ? "Running pipeline…"
                  : data.health.metered_operations_enabled
                    ? "Review and run pipeline"
                    : "Live operations disabled"}
              </button>
              {!data.health.metered_operations_enabled && (
                <p className="muted">
                  Set ALLOW_METERED_OPERATIONS=true in the backend environment to enable live execution.
                </p>
              )}
            </>
          )}
          {runError && (
            <p className="inline-error" role="alert">{runError}</p>
          )}
          <div className="pipeline-prerequisites">
            <span><i className={data.health.source_configured ? "dot dot-ready" : "dot"} />{data.health.source_provider} {data.health.source_configured ? "configured" : "not configured"}</span>
            <span><i className={data.health.gemini_configured ? "dot dot-ready" : "dot"} />Gemini {data.health.gemini_configured ? "configured" : "not configured"}</span>
          </div>
        </article>
        <article className="panel pipeline-latest">
          <div className="panel-heading">
            <div><span className="eyebrow">Execution record</span><h2>Latest run</h2></div>
            {run && <StatusPill status={run.status} />}
          </div>
          {!run ? (
            <EmptyState title="No pipeline run recorded">
              The API has not persisted an execution record yet.
            </EmptyState>
          ) : (
            <dl className="run-details">
              <div><dt>Run ID</dt><dd>{run.run_id}</dd></div>
              <div><dt>Started</dt><dd>{formatDate(run.started_at)}</dd></div>
              <div><dt>Finished</dt><dd>{formatDate(run.finished_at)}</dd></div>
              <div>
                <dt>Run context</dt>
                <dd>{run.display_label || `Source mode: ${run.source_mode || "Not reported"}`}</dd>
              </div>
              <div><dt>Records added</dt><dd>{run.sources_added}</dd></div>
              <div><dt>Duplicates skipped</dt><dd>{run.duplicates_skipped}</dd></div>
              <div><dt>Questions extracted</dt><dd>{run.questions_extracted}</dd></div>
              <div><dt>Question groups</dt><dd>{run.question_groups}</dd></div>
              <div><dt>Visibility rows</dt><dd>{run.visibility_rows}</dd></div>
              <div><dt>Content drafts</dt><dd>{run.content_drafts}</dd></div>
            </dl>
          )}
          {run?.error && <p className="inline-error">{run.error}</p>}
          {run && run.warnings.length > 0 && (
            <div className="warning-list">
              <strong>Warnings</strong>
              <ul>{run.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
            </div>
          )}
        </article>
      </section>
      <section className="panel quality-card" aria-label="Scheduler health">
        <span className="eyebrow">Scheduler health</span>
        <h2>{scheduler.status.replaceAll("_", " ")}</h2>
        <div className="quality-facts">
          <span>Owner <b>{scheduler.owner === "render_cron" ? "Render Cron" : scheduler.owner}</b></span>
          <span>In-process scheduler <b>{scheduler.runtime_enabled ? "enabled" : "disabled"}</b></span>
          <span>Last run <b>{scheduler.last_run_status || "No run recorded"}</b></span>
          <span>Last run time <b>{formatDate(scheduler.last_run_at)}</b></span>
          <span>Last successful run <b>{formatDate(scheduler.last_successful_run_at)}</b></span>
        </div>
        {scheduler.status === "external_owner" && (
          <p className="muted">
            The API does not control or independently verify the external schedule; this status is based on configuration and persisted pipeline history.
          </p>
        )}
      </section>
      <div className="panel-footnote">The API does not expose step-by-step progress. The status and counts above are taken from its persisted pipeline execution record.</div>
      {run && run.stage_statuses.length > 0 && (
        <section className="panel table-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">Stage status</span><h2>Execution checkpoints</h2></div>
          </div>
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th scope="col">Stage</th>
                <th scope="col">Status</th>
                <th scope="col">Timestamp</th>
              </tr></thead>
              <tbody>
                {run.stage_statuses.map((stage, index) => (
                  <tr key={`${stage.stage}-${stage.timestamp}-${index}`}>
                    <td>{stage.stage}</td>
                    <td><StatusPill status={stage.status} /></td>
                    <td>{formatDate(stage.timestamp)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <section className="panel table-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">Persisted history</span><h2>Recent pipeline runs</h2></div>
          <span className="subtle-count">{data.dashboard.pipeline_runs.length} runs</span>
        </div>
        {data.dashboard.pipeline_runs.length === 0 ? (
          <EmptyState title="No pipeline history">
            Execution records appear after the backend stores a run.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th scope="col">Started</th>
                <th scope="col">Status</th>
                <th scope="col">Source mode / run context</th>
                <th scope="col">Sources added</th>
                <th scope="col">Duplicates skipped</th>
                <th scope="col">Groups</th>
                <th scope="col">Drafts</th>
              </tr></thead>
              <tbody>
                {data.dashboard.pipeline_runs.map((item) => (
                  <tr key={item.run_id}>
                    <td>{formatDate(item.started_at)}</td>
                    <td><StatusPill status={item.status} /></td>
                    <td>{item.display_label || item.source_mode || "Not reported"}</td>
                    <td>{item.sources_added}</td>
                    <td>{item.duplicates_skipped}</td>
                    <td>{item.question_groups}</td>
                    <td>{item.content_drafts}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export function SourcesPage({ data }: { data: AppData }) {
  const provenance = data.dashboard.source_provenance;
  const sourceHealth = data.dashboard.source_health;
  const recentSources = provenance.recent_sources;
  const recentQueries = provenance.recent_queries;
  const platformCounts = Object.entries(provenance.platform_counts).sort((a, b) => b[1] - a[1]);
  const providerStatuses = Object.entries(sourceHealth.providers);
  const duplicateAliasCount = data.questionExclusions.filter((exclusion) =>
    exclusion.reason.startsWith("Duplicate source URL"),
  ).length;
  return (
    <div className="page-stack">
      {!data.health.source_configured && (
        <div className="notice-banner notice-amber">
          <span className="notice-mark" aria-hidden="true">!</span>
          <p>{provenance.provider} is not configured in the backend. The dashboard does not make provider calls by itself and does not substitute sample records.</p>
        </div>
      )}
      <section className="quality-grid">
        <article className="panel quality-card">
          <span className="eyebrow">Configured source provider</span>
          <h2>{provenance.provider}</h2>
          <p className="endpoint-value">{provenance.endpoint}</p>
          <p className="muted">
            Configuration does not mean this provider supplied the persisted records; observed source platforms are shown separately.
          </p>
          <div className="quality-facts">
            <span>Connection setting <b>{data.health.source_configured ? "configured" : "missing"}</b></span>
            <span>Persisted source records <b>{data.dashboard.source_count}</b></span>
            <span>Storage mode <b>{data.health.storage_mode}</b></span>
          </div>
        </article>
        <article className="panel quality-card">
          <span className="eyebrow">Source health</span>
          <h2>{sourceHealth.provider}</h2>
          <p className="muted">
            {sourceHealth.last_fetched_at
              ? `Last request: ${formatDate(sourceHealth.last_fetched_at)}`
              : "No source request has been recorded."}
          </p>
          <div className="quality-facts">
            <span>Successful requests <b>{sourceHealth.successful_event_count}</b></span>
            <span>Failed requests <b>{sourceHealth.failed_event_count}</b></span>
            <span>Quota remaining <b>{sourceHealth.quota_remaining ?? "Unavailable"}</b></span>
            <span>Last status <b>{sourceHealth.last_status_code ?? "Unavailable"}</b></span>
            <span>Duplicate URL aliases excluded <b>{duplicateAliasCount}</b></span>
            {providerStatuses.map(([provider, status]) => (
              <span key={provider}>
                {provider} requests <b>{status.successful_event_count}/{status.event_count} succeeded · {status.failed_event_count} failed</b>
                {status.last_error_code && <small className="muted block">Last error: {status.last_error_code}</small>}
              </span>
            ))}
          </div>
        </article>
        <article className="panel quality-card">
          <span className="eyebrow">Platform coverage</span>
          <h2>Observed source platforms</h2>
          {platformCounts.length === 0 ? (
            <p className="muted">No platform counts are available from persisted source records.</p>
          ) : (
            <div className="platform-count-list">
              {platformCounts.map(([name, count]) => (
                <div key={name}><span>{name}</span><strong>{count}</strong></div>
              ))}
            </div>
          )}
        </article>
      </section>

      <section className="panel table-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">Provider records</span><h2>Recent source provenance</h2></div>
          <span className="subtle-count">{recentSources.length} shown · up to 25</span>
        </div>
        {recentSources.length === 0 ? (
          <EmptyState title="No persisted source records">
            Source links and dates are not generated when the provider has not returned records.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th scope="col">Original question</th>
                <th scope="col">Provider ID</th>
                <th scope="col">Platform</th>
                <th scope="col">Published</th>
                <th scope="col">Request provenance</th>
              </tr></thead>
              <tbody>
                {recentSources.map((source, index) => (
                  <tr key={source.source_id || source.provider_id || `${source.source_url}-${index}`}>
                    <td className="question-cell">
                      {source.question || "No original question returned"}
                      {source.source_url && <a className="table-source-link" href={source.source_url} target="_blank" rel="noreferrer">Open actual source ↗</a>}
                    </td>
                    <td className="monospace">{source.provider_id || "Not supplied"}</td>
                    <td><span className="data-tag">{source.platform}</span></td>
                    <td>{formatDate(source.published_at)}</td>
                    <td>
                      <span>{source.topic || "Topic not supplied"}</span>
                      <small className="muted block">{source.request_id || "Request ID unavailable"}</small>
                      <small className="muted block">{formatDate(source.fetched_at)}</small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel table-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">Ingestion log</span><h2>Recent provider requests</h2></div>
          <span className="subtle-count">{recentQueries.length} events</span>
        </div>
        {recentQueries.length === 0 ? (
          <EmptyState title="No ingestion events recorded">
            Request status and quota errors will be shown when recorded by the backend.
          </EmptyState>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th scope="col">Topic</th>
                <th scope="col">Status</th>
                <th scope="col">Records</th>
                <th scope="col">Fetched</th>
                <th scope="col">Error</th>
              </tr></thead>
              <tbody>
                {recentQueries.map((event, index) => (
                  <tr key={event.event_id || `${event.topic}-${event.fetched_at}-${index}`}>
                    <td>{event.topic || "Not reported"}</td>
                    <td><StatusPill status={event.status_code ? String(event.status_code) : "not reported"} /></td>
                    <td>{event.result_count ?? "—"}</td>
                    <td>{formatDate(event.fetched_at)}</td>
                    <td>{event.error_message || event.error_code || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="table-footer">
          Duplicate canonical URLs are retained in storage for audit history but excluded from current question grouping with an explicit reason. Pipeline-run duplicate skips are shown only when recorded in an execution.
        </div>
      </section>
    </div>
  );
}
