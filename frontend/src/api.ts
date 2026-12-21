import type {
  ApiHealth,
  AppData,
  DashboardMetrics,
  IngestionEvent,
  PipelineRun,
  QuestionGroup,
  QuestionExclusion,
  QuestionSource,
  RecentSource,
  ShareOfVoiceRow,
  VerifiedDraft,
  VisibilityAnswerStatus,
  VisibilityCitationStatus,
  VisibilityQuestionResult,
  VisibilityRun,
} from "./types";

const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();
const API_BASE_URL = (
  configuredApiBaseUrl || (import.meta.env.DEV ? "http://127.0.0.1:8001" : "")
).replace(/\/+$/, "");
if (
  import.meta.env.PROD
  && (!API_BASE_URL || !/^https:\/\//i.test(API_BASE_URL))
) {
  throw new Error(
    "VITE_API_BASE_URL must be an HTTPS URL for a production frontend build.",
  );
}
let inFlightAppData: Promise<AppData> | null = null;
let apiAuthorization: string | null = null;

function encodeCredentials(username: string, password: string): string {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  let binary = "";
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return `Basic ${btoa(binary)}`;
}

export function setApiCredentials(
  username: string | null,
  password?: string,
): void {
  apiAuthorization =
    username === null ? null : encodeCredentials(username, password ?? "");
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}
type JsonRecord = Record<string, unknown>;

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requiredString(record: JsonRecord, key: string, context: string): string {
  const value = record[key];
  if (typeof value !== "string") {
    throw new Error(`Invalid ${context}: expected "${key}" to be a string.`);
  }
  return value;
}

function optionalString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function requiredNumber(record: JsonRecord, key: string, context: string): number {
  const value = record[key];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`Invalid ${context}: expected "${key}" to be a number.`);
  }
  return value;
}

function requiredBoolean(record: JsonRecord, key: string, context: string): boolean {
  const value = record[key];
  if (typeof value !== "boolean") {
    throw new Error(`Invalid ${context}: expected "${key}" to be a boolean.`);
  }
  return value;
}

function arrayValue(value: unknown, context: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new Error(`Invalid ${context}: expected an array.`);
  }
  return value;
}

function stringArray(value: unknown, context: string): string[] {
  return arrayValue(value, context).map((item) => {
    if (typeof item !== "string") {
      throw new Error(`Invalid ${context}: expected string items.`);
    }
    return item;
  });
}

function parseHealth(value: unknown): ApiHealth {
  if (!isRecord(value)) {
    throw new Error("Invalid /health response: expected an object.");
  }
  return {
    status: requiredString(value, "status", "/health"),
    storage_mode: requiredString(value, "storage_mode", "/health"),
    source_provider: requiredString(value, "source_provider", "/health"),
    source_configured: requiredBoolean(value, "source_configured", "/health"),
    groundsocial_configured: requiredBoolean(value, "groundsocial_configured", "/health"),
    gemini_configured: requiredBoolean(value, "gemini_configured", "/health"),
    scheduled_pipeline_enabled: requiredBoolean(value, "scheduled_pipeline_enabled", "/health"),
    metered_operations_enabled: requiredBoolean(
      value,
      "metered_operations_enabled",
      "/health",
    ),
  };
}

function parseSource(value: unknown): QuestionSource {
  if (!isRecord(value)) {
    throw new Error("Invalid /questions source: expected an object.");
  }
  const provenance = isRecord(value.provenance) ? value.provenance : {};
  return {
    source_id: requiredString(value, "source_id", "/questions source"),
    provider_id: optionalString(value.provider_id),
    question: requiredString(value, "question", "/questions source"),
    platform: requiredString(value, "platform", "/questions source"),
    published_at: requiredString(value, "published_at", "/questions source"),
    source_url: requiredString(value, "source_url", "/questions source"),
    provenance: provenance as QuestionSource["provenance"],
  };
}

function parseQuestionGroup(value: unknown): QuestionGroup {
  if (!isRecord(value)) {
    throw new Error("Invalid /questions group: expected an object.");
  }

  const platformDistribution: Record<string, number> = {};
  if (isRecord(value.platform_distribution)) {
    for (const [platform, count] of Object.entries(value.platform_distribution)) {
      if (typeof count === "number" && Number.isFinite(count)) {
        platformDistribution[platform] = count;
      }
    }
  }
  const attributions = Array.isArray(value.source_attributions)
    ? value.source_attributions.filter(isRecord).map((attribution) =>
        Object.fromEntries(
          Object.entries(attribution).filter(
            (entry): entry is [string, string] => typeof entry[1] === "string",
          ),
        ),
      )
    : [];
  return {
    group_id: requiredString(value, "group_id", "/questions group"),
    question: requiredString(value, "question", "/questions group"),
    mentions: requiredNumber(value, "mentions", "/questions group"),
    latest_date: requiredString(value, "latest_date", "/questions group"),
    example_urls: stringArray(value.example_urls, "/questions example_urls"),
    source_ids: stringArray(value.source_ids, "/questions source_ids"),
    rank_score: typeof value.rank_score === "number" ? value.rank_score : 0,
    question_variations: Array.isArray(value.question_variations)
      ? stringArray(value.question_variations, "/questions question_variations")
      : [],
    platform_distribution: platformDistribution,
    confidence: typeof value.confidence === "number" ? value.confidence : null,
    grouping_method:
      typeof value.grouping_method === "string" ? value.grouping_method : "unknown",
    grouping_evidence: Array.isArray(value.grouping_evidence)
      ? stringArray(value.grouping_evidence, "/questions grouping_evidence")
      : [],
    source_attributions: attributions,
    sources: arrayValue(value.sources, "/questions sources").map(parseSource),
  };
}

function parseQuestionExclusion(value: unknown): QuestionExclusion {
  if (!isRecord(value)) {
    throw new Error("Invalid /questions exclusion: expected an object.");
  }
  return {
    exclusion_id: requiredString(value, "exclusion_id", "/questions exclusion"),
    source_id: requiredString(value, "source_id", "/questions exclusion"),
    provider_id: optionalString(value.provider_id),
    original_title: requiredString(value, "original_title", "/questions exclusion"),
    source_url: requiredString(value, "source_url", "/questions exclusion"),
    site: requiredString(value, "site", "/questions exclusion"),
    published_at: requiredString(value, "published_at", "/questions exclusion"),
    reason: requiredString(value, "reason", "/questions exclusion"),
    rule_version: requiredString(value, "rule_version", "/questions exclusion"),
  };
}

function parseShareRow(value: unknown): ShareOfVoiceRow {
  if (!isRecord(value)) {
    throw new Error("Invalid share-of-voice row: expected an object.");
  }
  const citationEvidenceStatus =
    optionalString(value.citation_evidence_status) ?? "legacy_unverified";
  if (
    !["verified", "metadata_unavailable", "legacy_unverified"].includes(
      citationEvidenceStatus,
    )
  ) {
    throw new Error("Invalid citation evidence status.");
  }
  return {
    run_date: requiredString(value, "run_date", "share-of-voice row"),
    model: requiredString(value, "model", "share-of-voice row"),
    brand: requiredString(value, "brand", "share-of-voice row"),
    answers_mentioning: requiredNumber(value, "answers_mentioning", "share-of-voice row"),
    total_questions: requiredNumber(value, "total_questions", "share-of-voice row"),
    question_set_version: requiredString(value, "question_set_version", "share-of-voice row"),
    evaluation_type: requiredString(value, "evaluation_type", "share-of-voice row"),
    share_percent: requiredNumber(value, "share_percent", "share-of-voice row"),
    run_id: optionalString(value.run_id),
    evaluated_at: optionalString(value.evaluated_at),
    answers_citing_brand:
      typeof value.answers_citing_brand === "number" ? value.answers_citing_brand : null,
    citation_evidence_status:
      citationEvidenceStatus as ShareOfVoiceRow["citation_evidence_status"],
  };
}

function parseVisibilityQuestionResult(value: unknown): VisibilityQuestionResult {
  if (!isRecord(value)) {
    throw new Error("Invalid visibility question result: expected an object.");
  }
  const answerStatus = requiredString(value, "answer_status", "visibility question result");
  const citationStatus = requiredString(value, "citation_status", "visibility question result");
  const answerStatuses: VisibilityAnswerStatus[] = [
    "success",
    "failed",
    "empty",
    "refused",
    "incomplete",
  ];
  const citationStatuses: VisibilityCitationStatus[] = [
    "official_brand_website_cited",
    "other_url_present",
    "no_citation",
    "citation_metadata_unavailable",
  ];
  if (!answerStatuses.includes(answerStatus as VisibilityAnswerStatus)) {
    throw new Error("Invalid visibility answer status.");
  }
  if (!citationStatuses.includes(citationStatus as VisibilityCitationStatus)) {
    throw new Error("Invalid visibility citation status.");
  }
  const groundingSources = arrayValue(
    value.grounding_sources,
    "visibility grounding sources",
  ).map((source) => {
    if (!isRecord(source)) {
      throw new Error("Invalid visibility grounding source.");
    }
    return {
      url: requiredString(source, "url", "visibility grounding source"),
      source_type: requiredString(source, "source_type", "visibility grounding source"),
      title: optionalString(source.title),
    };
  });
  return {
    question_index: requiredNumber(value, "question_index", "visibility question result"),
    question_id: optionalString(value.question_id) ?? "",
    question: requiredString(value, "question", "visibility question result"),
    answer_status: answerStatus as VisibilityAnswerStatus,
    citation_status: citationStatus as VisibilityCitationStatus,
    brands_mentioned: stringArray(value.brands_mentioned, "brands mentioned"),
    official_cited_brands: stringArray(value.official_cited_brands, "official cited brands"),
    citation_domains: stringArray(value.citation_domains, "citation domains"),
    brand_mention_evidence: isRecord(value.brand_mention_evidence)
      ? Object.fromEntries(
          Object.entries(value.brand_mention_evidence).map(([brand, evidence]) => [
            brand,
            stringArray(evidence, "brand mention evidence"),
          ]),
        )
      : {},
    grounding_sources: groundingSources,
    answer_urls: stringArray(value.answer_urls, "answer URLs"),
    error_type: optionalString(value.error_type),
    error_code: optionalString(value.error_code),
  };
}

function parseVisibilityRun(value: unknown): VisibilityRun {
  if (!isRecord(value)) {
    throw new Error("Invalid visibility run: expected an object.");
  }
  const status = requiredString(value, "status", "visibility run");
  if (!["running", "completed", "partial", "failed"].includes(status)) {
    throw new Error("Invalid visibility run status.");
  }
  return {
    run_id: requiredString(value, "run_id", "visibility run"),
    run_date: requiredString(value, "run_date", "visibility run"),
    started_at: requiredString(value, "started_at", "visibility run"),
    finished_at: optionalString(value.finished_at),
    model: requiredString(value, "model", "visibility run"),
    question_set_version: requiredString(value, "question_set_version", "visibility run"),
    status: status as VisibilityRun["status"],
    expected_questions: requiredNumber(value, "expected_questions", "visibility run"),
    successful_questions: requiredNumber(value, "successful_questions", "visibility run"),
    failed_questions: requiredNumber(value, "failed_questions", "visibility run"),
    empty_questions: requiredNumber(value, "empty_questions", "visibility run"),
    refused_questions: requiredNumber(value, "refused_questions", "visibility run"),
    incomplete_questions: requiredNumber(value, "incomplete_questions", "visibility run"),
    question_results: arrayValue(value.question_results, "visibility question results").map(
      parseVisibilityQuestionResult,
    ),
  };
}

function parsePipelineRun(value: unknown): PipelineRun | null {
  if (value === null || value === undefined) {
    return null;
  }
  if (!isRecord(value)) {
    throw new Error("Invalid dashboard pipeline run: expected an object or null.");
  }
  const status = requiredString(value, "status", "pipeline run");
  if (!["running", "completed", "partial", "failed"].includes(status)) {
    throw new Error("Invalid pipeline run status.");
  }
  const stageStatuses = arrayValue(
    value.stage_statuses ?? [],
    "pipeline stage statuses",
  ).map((stage) => {
    if (!isRecord(stage)) {
      throw new Error("Invalid pipeline stage status.");
    }
    return {
      stage: requiredString(stage, "stage", "pipeline stage status"),
      status: requiredString(stage, "status", "pipeline stage status"),
      timestamp: requiredString(stage, "timestamp", "pipeline stage status"),
      ...Object.fromEntries(
        Object.entries(stage).filter(
          (entry): entry is [string, string | number | boolean | null] =>
            entry[0] !== "stage"
            && entry[0] !== "status"
            && entry[0] !== "timestamp"
            && (
              typeof entry[1] === "string"
              || typeof entry[1] === "number"
              || typeof entry[1] === "boolean"
              || entry[1] === null
            ),
        ),
      ),
    };
  });
  return {
    run_id: requiredString(value, "run_id", "pipeline run"),
    started_at: requiredString(value, "started_at", "pipeline run"),
    finished_at: optionalString(value.finished_at),
    status: status as PipelineRun["status"],
    source_mode: optionalString(value.source_mode),
    display_label: optionalString(value.display_label),
    sources_added: requiredNumber(value, "sources_added", "pipeline run"),
    duplicates_skipped:
      typeof value.duplicates_skipped === "number"
        ? value.duplicates_skipped
        : 0,
    questions_extracted: requiredNumber(value, "questions_extracted", "pipeline run"),
    question_groups: requiredNumber(value, "question_groups", "pipeline run"),
    visibility_rows: requiredNumber(value, "visibility_rows", "pipeline run"),
    content_drafts: requiredNumber(value, "content_drafts", "pipeline run"),
    stage_statuses: stageStatuses,
    warnings: stringArray(value.warnings, "pipeline run warnings"),
    error: optionalString(value.error),
  };
}

function parseRecentSource(value: unknown): RecentSource {
  if (!isRecord(value)) {
    throw new Error("Invalid dashboard source provenance record.");
  }
  return {
    source_id: optionalString(value.source_id),
    question: requiredString(value, "question", "dashboard source"),
    provider_id: optionalString(value.provider_id),
    platform: requiredString(value, "platform", "dashboard source"),
    published_at: requiredString(value, "published_at", "dashboard source"),
    source_url: requiredString(value, "source_url", "dashboard source"),
    topic: optionalString(value.topic),
    request_id: optionalString(value.request_id),
    fetched_at: optionalString(value.fetched_at),
  };
}

function parseIngestionEvent(value: unknown): IngestionEvent {
  if (!isRecord(value)) {
    throw new Error("Invalid dashboard ingestion event.");
  }
  return {
    event_id: optionalString(value.event_id) ?? undefined,
    provider: optionalString(value.provider) ?? undefined,
    endpoint: optionalString(value.endpoint) ?? undefined,
    topic: optionalString(value.topic) ?? undefined,
    fetched_at: optionalString(value.fetched_at) ?? undefined,
    status_code: typeof value.status_code === "number" ? value.status_code : null,
    result_count: typeof value.result_count === "number" ? value.result_count : undefined,
    error_code: optionalString(value.error_code),
    error_message: optionalString(value.error_message),
  };
}

function parseDashboard(value: unknown): DashboardMetrics {
  if (!isRecord(value) || !isRecord(value.source_provenance)) {
    throw new Error("Invalid /dashboard response: expected a dashboard object.");
  }
  const provenance = value.source_provenance;
  const health = isRecord(value.source_health) ? value.source_health : {};
  const scheduler = isRecord(value.scheduler_health) ? value.scheduler_health : {};
  const platformCounts: Record<string, number> = {};
  const providerHealth: DashboardMetrics["source_health"]["providers"] = {};
  if (isRecord(provenance.platform_counts)) {
    for (const [platform, count] of Object.entries(provenance.platform_counts)) {
      if (typeof count === "number" && Number.isFinite(count)) {
        platformCounts[platform] = count;
      }
      if (isRecord(health.providers)) {
        for (const [provider, entry] of Object.entries(health.providers)) {
          if (!isRecord(entry)) continue;
          providerHealth[provider] = {
            event_count: typeof entry.event_count === "number" ? entry.event_count : 0,
            successful_event_count:
              typeof entry.successful_event_count === "number"
                ? entry.successful_event_count
                : 0,
            failed_event_count:
              typeof entry.failed_event_count === "number" ? entry.failed_event_count : 0,
            last_fetched_at: optionalString(entry.last_fetched_at),
            last_status_code:
              typeof entry.last_status_code === "number" ? entry.last_status_code : null,
            last_error_code: optionalString(entry.last_error_code),
            quota_remaining:
              typeof entry.quota_remaining === "number" ? entry.quota_remaining : null,
          };
        }
      }
    }
  }
  return {
    source_count: requiredNumber(value, "source_count", "/dashboard"),
    question_group_count: requiredNumber(value, "question_group_count", "/dashboard"),
    content_draft_count: requiredNumber(value, "content_draft_count", "/dashboard"),
    share_of_voice_row_count: requiredNumber(value, "share_of_voice_row_count", "/dashboard"),
    latest_run: parsePipelineRun(value.latest_run),
    pipeline_runs: arrayValue(value.pipeline_runs, "/dashboard pipeline_runs").map((run) => {
      const parsed = parsePipelineRun(run);
      if (!parsed) {
        throw new Error("Invalid dashboard pipeline run: expected an execution record.");
      }
      return parsed;
    }),
    scheduler_health: {
      owner: optionalString(scheduler.owner) ?? "unknown",
      status: optionalString(scheduler.status) ?? "unknown",
      runtime_enabled: scheduler.runtime_enabled === true,
      last_run_status: optionalString(scheduler.last_run_status),
      last_run_at: optionalString(scheduler.last_run_at),
      last_successful_run_at: optionalString(scheduler.last_successful_run_at),
      last_successful_run_id: optionalString(scheduler.last_successful_run_id),
    },
    latest_share_of_voice: arrayValue(
      value.latest_share_of_voice,
      "/dashboard latest_share_of_voice",
    ).map(parseShareRow),
    data_mode: optionalString(value.data_mode),
    source_provenance: {
      provider: requiredString(provenance, "provider", "source provenance"),
      endpoint: requiredString(provenance, "endpoint", "source provenance"),
      platform_counts: platformCounts,
      recent_queries: arrayValue(provenance.recent_queries, "recent queries").map(
        parseIngestionEvent,
      ),
      recent_sources: arrayValue(provenance.recent_sources, "recent sources").map(
        parseRecentSource,
      ),
    },
    source_health: {
      provider:
        optionalString(health.provider) ?? requiredString(provenance, "provider", "source provenance"),
      event_count:
        typeof health.event_count === "number" ? health.event_count : 0,
      successful_event_count:
        typeof health.successful_event_count === "number"
          ? health.successful_event_count
          : 0,
      failed_event_count:
        typeof health.failed_event_count === "number"
          ? health.failed_event_count
          : 0,
      last_fetched_at: optionalString(health.last_fetched_at),
      last_status_code:
        typeof health.last_status_code === "number" ? health.last_status_code : null,
      last_error_code: optionalString(health.last_error_code),
      quota_remaining:
        typeof health.quota_remaining === "number" ? health.quota_remaining : null,
      providers: providerHealth,
    },
    visibility_note: requiredString(value, "visibility_note", "/dashboard"),
  };
}

function parseDraft(value: unknown): VerifiedDraft {
  if (!isRecord(value)) {
    throw new Error("Invalid /content draft: expected an object.");
  }
  return {
    file: requiredString(value, "file", "/content draft"),
    content: requiredString(value, "content", "/content draft"),
    sources: stringArray(value.sources, "/content draft sources"),
  };
}

async function requestJson(path: string, init?: RequestInit, timeoutMs = 20_000): Promise<unknown> {
  const headers = new Headers(init?.headers);
  if (apiAuthorization) headers.set("Authorization", apiAuthorization);
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    signal: init?.signal ?? AbortSignal.timeout(timeoutMs),
  });
  const text = await response.text();
  let payload: unknown;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }
  if (!response.ok) {
    const detail =
      isRecord(payload) && typeof payload.detail === "string"
        ? payload.detail
        : typeof payload === "string" && payload.trim()
          ? payload
          : response.statusText || "The API request failed.";
    throw new ApiError(response.status, detail);
  }
  return payload;
}

export function fetchAppData(publicDemoMode = false): Promise<AppData> {
  if (inFlightAppData) return inFlightAppData;
  const promise = loadAppData(publicDemoMode).finally(() => {
    if (inFlightAppData === promise) inFlightAppData = null;
  });
  inFlightAppData = promise;
  return promise;
}

async function loadAppData(publicDemoMode: boolean): Promise<AppData> {
  if (!publicDemoMode) await requestJson("/auth/check");
  const [healthPayload, dashboardPayload, questionsPayload, visibilityPayload, contentPayload] =
    await Promise.all([
      requestJson("/health"),
      requestJson("/dashboard"),
      requestJson("/questions"),
      requestJson("/share-of-voice"),
      requestJson("/content"),
    ]);

  if (!isRecord(questionsPayload) || !isRecord(visibilityPayload) || !isRecord(contentPayload)) {
    throw new Error("The API returned an invalid response shape.");
  }

  return {
    health: parseHealth(healthPayload),
    dashboard: parseDashboard(dashboardPayload),
    groups: arrayValue(questionsPayload.groups, "/questions groups").map(parseQuestionGroup),
    questionSourceCount: requiredNumber(
      questionsPayload,
      "source_record_count",
      "/questions",
    ),
    questionSelectedGroupCount: requiredNumber(
      questionsPayload,
      "selected_group_count",
      "/questions",
    ),
    questionExcludedRecordCount: requiredNumber(
      questionsPayload,
      "excluded_record_count",
      "/questions",
    ),
    questionExclusions: arrayValue(
      questionsPayload.exclusions,
      "/questions exclusions",
    ).map(parseQuestionExclusion),
    shareOfVoice: arrayValue(visibilityPayload.rows, "/share-of-voice rows").map(parseShareRow),
    visibilityRuns: arrayValue(visibilityPayload.runs, "/share-of-voice runs").map(
      parseVisibilityRun,
    ),
    visibilityRunEnabled: requiredBoolean(
      visibilityPayload,
      "run_enabled",
      "/share-of-voice",
    ),
    visibilityMaxRequestAttempts: requiredNumber(
      visibilityPayload,
      "max_request_attempts",
      "/share-of-voice",
    ),
    drafts: arrayValue(contentPayload.drafts, "/content drafts").map(parseDraft),
  };
}

export async function runShareOfVoice(): Promise<VisibilityRun> {
  const payload = await requestJson(
    "/share-of-voice/run",
    { method: "POST" },
    5 * 60 * 1000,
  );
  return parseVisibilityRun(payload);
}

export async function runPipeline(): Promise<PipelineRun> {
  const payload = await requestJson(
    "/pipeline/run",
    { method: "POST" },
    15 * 60 * 1000,
  );
  const run = parsePipelineRun(payload);
  if (!run) {
    throw new Error("The API did not return a pipeline execution record.");
  }
  return run;
}

export async function downloadCsv(path: string): Promise<void> {
  const headers = new Headers();
  if (apiAuthorization) headers.set("Authorization", apiAuthorization);
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers,
    signal: AbortSignal.timeout(20_000),
  });
  if (!response.ok) {
    const text = await response.text();
    let detail = response.statusText || "The export request failed.";
    try {
      const payload: unknown = text ? JSON.parse(text) : null;
      if (isRecord(payload) && typeof payload.detail === "string") detail = payload.detail;
    } catch {
      if (text.trim()) detail = text;
    }

    throw new ApiError(response.status, detail);
  }
  const blobUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = blobUrl;
  const disposition = response.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/i);
  link.download = match?.[1] || "export.csv";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1_000);
}

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}
