export interface ApiHealth {
  status: string;
  storage_mode: string;
  source_provider: string;
  source_configured: boolean;
  groundsocial_configured: boolean;
  gemini_configured: boolean;
  scheduled_pipeline_enabled: boolean;
  metered_operations_enabled: boolean;
}

export interface QuestionSource {
  source_id: string;
  provider_id: string | null;
  question: string;
  platform: string;
  published_at: string;
  source_url: string;
  provenance: Record<string, string | number | null>;
}

export interface QuestionGroup {
  group_id: string;
  question: string;
  mentions: number;
  latest_date: string;
  example_urls: string[];
  source_ids: string[];
  rank_score: number;
  question_variations: string[];
  platform_distribution: Record<string, number>;
  confidence: number | null;
  grouping_method: string;
  grouping_evidence: string[];
  source_attributions: Record<string, string>[];
  sources: QuestionSource[];
}

export interface QuestionExclusion {
  exclusion_id: string;
  source_id: string;
  provider_id: string | null;
  original_title: string;
  source_url: string;
  site: string;
  published_at: string;
  reason: string;
  rule_version: string;
}

export interface ShareOfVoiceRow {
  run_date: string;
  model: string;
  brand: string;
  answers_mentioning: number;
  total_questions: number;
  question_set_version: string;
  evaluation_type: string;
  share_percent: number;
  run_id: string | null;
  evaluated_at: string | null;
  answers_citing_brand: number | null;
  citation_evidence_status: "verified" | "metadata_unavailable" | "legacy_unverified";
}

export type VisibilityAnswerStatus =
  | "success"
  | "failed"
  | "empty"
  | "refused"
  | "incomplete";

export type VisibilityCitationStatus =
  | "official_brand_website_cited"
  | "other_url_present"
  | "no_citation"
  | "citation_metadata_unavailable";

export interface VisibilityGroundingSource {
  url: string;
  source_type: string;
  title: string | null;
}

export interface VisibilityQuestionResult {
  question_index: number;
  question_id: string;
  question: string;
  answer_status: VisibilityAnswerStatus;
  citation_status: VisibilityCitationStatus;
  brands_mentioned: string[];
  official_cited_brands: string[];
  citation_domains: string[];
  brand_mention_evidence: Record<string, string[]>;
  grounding_sources: VisibilityGroundingSource[];
  answer_urls: string[];
  error_type: string | null;
  error_code: string | null;
}

export interface VisibilityRun {
  run_id: string;
  run_date: string;
  started_at: string;
  finished_at: string | null;
  model: string;
  question_set_version: string;
  status: "running" | "completed" | "partial" | "failed";
  expected_questions: number;
  successful_questions: number;
  failed_questions: number;
  empty_questions: number;
  refused_questions: number;
  incomplete_questions: number;
  question_results: VisibilityQuestionResult[];
}

export interface VerifiedDraft {
  file: string;
  content: string;
  sources: string[];
}

export interface PipelineRun {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  status: "running" | "completed" | "partial" | "failed";
  source_mode: string | null;
  display_label: string | null;
  sources_added: number;
  duplicates_skipped: number;
  questions_extracted: number;
  question_groups: number;
  visibility_rows: number;
  content_drafts: number;
  stage_statuses: PipelineStageStatus[];
  warnings: string[];
  error: string | null;
}

export interface PipelineStageStatus {
  stage: string;
  status: string;
  timestamp: string;
  [key: string]: string | number | boolean | null;
}

export interface RecentSource {
  source_id: string | null;
  question: string;
  provider_id: string | null;
  platform: string;
  published_at: string;
  source_url: string;
  topic: string | null;
  request_id: string | null;
  fetched_at: string | null;
}

export interface IngestionEvent {
  event_id?: string;
  provider?: string;
  endpoint?: string;
  topic?: string;
  fetched_at?: string;
  status_code?: number | null;
  result_count?: number;
  error_code?: string | null;
  error_message?: string | null;
}

export interface SourceProviderHealth {
  event_count: number;
  successful_event_count: number;
  failed_event_count: number;
  last_fetched_at: string | null;
  last_status_code: number | null;
  last_error_code: string | null;
  quota_remaining: number | null;
}

export interface DashboardMetrics {
  source_count: number;
  question_group_count: number;
  content_draft_count: number;
  share_of_voice_row_count: number;
  latest_run: PipelineRun | null;
  pipeline_runs: PipelineRun[];
  latest_share_of_voice: ShareOfVoiceRow[];
  scheduler_health: {
    owner: string;
    status: string;
    runtime_enabled: boolean;
    last_run_status: string | null;
    last_run_at: string | null;
    last_successful_run_at: string | null;
    last_successful_run_id: string | null;
  };
  data_mode: string | null;
  source_provenance: {
    provider: string;
    endpoint: string;
    platform_counts: Record<string, number>;
    recent_queries: IngestionEvent[];
    recent_sources: RecentSource[];
  };
  source_health: {
    provider: string;
    event_count: number;
    successful_event_count: number;
    failed_event_count: number;
    last_fetched_at: string | null;
    last_status_code: number | null;
    last_error_code: string | null;
    quota_remaining: number | null;
    providers: Record<string, SourceProviderHealth>;
  };
  visibility_note: string;
}

export interface AppData {
  health: ApiHealth;
  dashboard: DashboardMetrics;
  groups: QuestionGroup[];
  questionSourceCount: number;
  questionSelectedGroupCount: number;
  questionExcludedRecordCount: number;
  questionExclusions: QuestionExclusion[];
  shareOfVoice: ShareOfVoiceRow[];
  visibilityRuns: VisibilityRun[];
  visibilityRunEnabled: boolean;
  visibilityMaxRequestAttempts: number;
  drafts: VerifiedDraft[];
}
