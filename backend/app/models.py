from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


VERIFIED_SOURCE_TYPES = frozenset({"groundsocial", "stackexchange", "reddit"})


class SourceDiscussion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_id: str
    provider_id: str | None = None
    source_url: str = ""
    title: str
    text: str = ""
    original_question: str
    platform: str = "unknown"
    published_at: str = ""
    source_type: str = "groundsocial"
    provenance: dict[str, Any] = Field(default_factory=dict)
    extracted: bool = False


class QuestionMention(BaseModel):
    mention_id: str
    source_id: str
    provider_id: str | None = None
    original_title: str = ""
    site: str = ""
    source_url: str = ""
    question: str
    published_at: str
    source_type: str = "groundsocial"
    platform: str = "unknown"
    provenance: dict[str, Any] = Field(default_factory=dict)


class QuestionExclusion(BaseModel):
    exclusion_id: str
    source_id: str
    provider_id: str | None = None
    original_title: str
    source_url: str = ""
    site: str = ""
    published_at: str = ""
    reason: str
    rule_version: str


class QuestionGroup(BaseModel):
    group_id: str
    question: str
    scope_rule_version: str | None = None
    mentions: int
    latest_date: str
    example_urls: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    rank_score: float = 0.0
    question_variations: list[str] = Field(default_factory=list)
    platform_distribution: dict[str, int] = Field(default_factory=dict)
    confidence: float | None = None
    grouping_method: str = "single_source"
    grouping_evidence: list[str] = Field(default_factory=list)
    source_attributions: list[dict[str, str]] = Field(default_factory=list)


class ShareOfVoiceRow(BaseModel):
    run_date: str
    model: str
    brand: str
    answers_mentioning: int
    total_questions: int
    question_set_version: str
    evaluation_type: str = "model_generated_recommendations"
    run_id: str | None = None
    evaluated_at: str | None = None
    answers_citing_brand: int | None = None


class VisibilityAnswerRecord(BaseModel):
    response_id: str
    run_id: str
    question_id: str
    question_set_version: str
    question_index: int
    question: str
    model: str
    evaluated_at: str
    answer_status: Literal["success", "failed", "empty", "refused", "incomplete"]
    answer_text: str | None = None
    provider_response_id: str | None = None
    brands_mentioned: list[str] = Field(default_factory=list)
    grounding_metadata_available: bool = False
    grounding_metadata: dict[str, Any] | None = None
    citation_metadata: dict[str, Any] | None = None
    grounding_sources: list[dict[str, str]] = Field(default_factory=list)
    answer_urls: list[str] = Field(default_factory=list)
    official_cited_brands: list[str] = Field(default_factory=list)
    citation_domains: list[str] = Field(default_factory=list)
    brand_mention_evidence: dict[str, list[str]] = Field(default_factory=dict)
    citation_status: Literal[
        "official_brand_website_cited",
        "other_url_present",
        "no_citation",
        "citation_metadata_unavailable",
    ] = "citation_metadata_unavailable"
    finish_reason: str | None = None
    model_version: str | None = None
    usage_metadata: dict[str, Any] | None = None
    error_type: str | None = None
    error_code: str | None = None


class VisibilityRun(BaseModel):
    run_id: str
    run_date: str
    started_at: str
    finished_at: str | None = None
    model: str
    question_set_version: str
    status: Literal["running", "completed", "partial", "failed"]
    expected_questions: int
    successful_questions: int = 0
    failed_questions: int = 0
    empty_questions: int = 0
    refused_questions: int = 0
    incomplete_questions: int = 0


class PipelineRun(BaseModel):
    run_id: str
    started_at: str
    finished_at: str | None = None
    status: Literal["running", "completed", "partial", "failed"]
    source_mode: str | None = None
    sources_added: int = 0
    duplicates_skipped: int = 0
    questions_extracted: int = 0
    question_groups: int = 0
    visibility_rows: int = 0
    content_drafts: int = 0
    stage_statuses: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
