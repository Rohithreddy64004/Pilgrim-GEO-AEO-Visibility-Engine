import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.app.config import Settings, settings
from backend.app.database import DataStore, get_store
from backend.app.models import (
    PipelineRun,
    QuestionGroup,
    QuestionMention,
    ShareOfVoiceRow,
    SourceDiscussion,
    VERIFIED_SOURCE_TYPES,
)
from backend.app.services.content_generator import generate_content_drafts
from backend.app.services.exports import write_questions_csv, write_share_of_voice_csv
from backend.app.services.gemini_service import GeminiService
from backend.app.services.groundsocial_client import GroundsocialClient, GroundsocialFetchResult
from backend.app.services.question_extractor import QuestionExtractor
from backend.app.services.question_grouper import QuestionGrouper
from backend.app.services.stackexchange_client import StackExchangeClient
from backend.app.services.visibility import BRANDS
from backend.app.services.visibility_runner import run_isolated_sov_evaluation


logger = logging.getLogger(__name__)


class PipelineRunner:
    def __init__(
        self,
        config: Settings = settings,
        store: DataStore | None = None,
        groundsocial_client: Any | None = None,
        gemini: GeminiService | None = None,
        source_client: Any | None = None,
    ) -> None:
        self.config = config
        self.store = store or get_store()
        if source_client is not None:
            self.source_client = source_client
            self.source_provider = config.source_provider
        elif groundsocial_client is not None:
            self.source_client = groundsocial_client
            self.source_provider = "groundsocial"
        elif config.source_provider == "stackexchange":
            self.source_client = StackExchangeClient(config=config)
            self.source_provider = "stackexchange"
        else:
            self.source_client = GroundsocialClient(config=config)
            self.source_provider = "groundsocial"
        self.groundsocial_client = self.source_client
        self.gemini = gemini or GeminiService(
            config.gemini_api_key,
            model=config.gemini_model,
            embedding_model=config.gemini_embedding_model,
            retry_attempts=config.retry_attempts,
        )

    def _collect_sources(self) -> tuple[GroundsocialFetchResult, str, list[str]]:
        if self.config.demo_mode:
            return (
                GroundsocialFetchResult(),
                f"{self.source_provider}_skipped",
                [
                    "DEMO_MODE is enabled; source requests were skipped. "
                    "No synthetic research was generated."
                ],
            )
        if self.source_provider == "groundsocial" and not self.config.groundsocial_configured:
            return (
                GroundsocialFetchResult(),
                "groundsocial_unconfigured",
                ["GROUNDSOCIAL_API_KEY is unavailable; no audience data was collected."],
            )
        if self.source_provider == "stackexchange":
            latest_published = max(
                (
                    self._to_epoch(document.get("published_at"))
                    for document in self.store.get_all("sources")
                    if document.get("source_type") == "stackexchange"
                    and self._to_epoch(document.get("published_at")) is not None
                ),
                default=None,
            )
            result = self.source_client.fetch_topics(
                fromdate=int(latest_published) if latest_published is not None else None
            )
        else:
            result = self.source_client.fetch_topics()
        return result, self.source_provider, list(result.warnings)

    @staticmethod
    def _to_epoch(value: Any) -> float | None:
        if not isinstance(value, str) or not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()

    def ingest_sources(self) -> dict[str, Any]:
        result, mode, warnings = self._collect_sources()
        unique_sources = {source.source_id: source for source in result.discussions}
        existing_sources = {
            document["source_id"]: document
            for document in self.store.get_all("sources")
            if "source_id" in document
        }
        source_documents = []
        for source in unique_sources.values():
            document = source.model_dump(mode="json")
            previous = existing_sources.get(source.source_id)
            if previous:
                document["extracted"] = bool(previous.get("extracted"))
                old_provenance = previous.get("provenance", {})
                new_provenance = document.get("provenance", {})
                old_topics = old_provenance.get("topics", [old_provenance.get("topic")])
                new_topics = new_provenance.get("topics", [new_provenance.get("topic")])
                merged_topics = sorted(
                    {topic for topic in [*old_topics, *new_topics] if isinstance(topic, str) and topic}
                )
                if merged_topics:
                    new_provenance["topics"] = merged_topics
                platform_values = {
                    value
                    for value in (previous.get("platform"), source.platform)
                    if isinstance(value, str) and value and value != "unknown"
                }
                if len(platform_values) > 1:
                    new_provenance["platforms"] = sorted(platform_values)
            source_documents.append(document)
        added = self.store.upsert_many(
            "sources",
            "source_id",
            source_documents,
        )
        events_added = self.store.upsert_many(
            "ingestion_events",
            "event_id",
            result.events,
        ) if result.events else 0
        return {
            "source_mode": mode,
            "provider": self.source_provider,
            "endpoint": self.source_client.endpoint,
            "sources_seen": len(unique_sources),
            "sources_added": added,
            "events_recorded": events_added,
            "warnings": warnings,
        }

    def _extract_unprocessed(self) -> int:
        source_documents = self.store.get_all("sources")
        pending = [
            SourceDiscussion.model_validate(document)
            for document in source_documents
            if document.get("source_type") in VERIFIED_SOURCE_TYPES
            and not document.get("extracted", False)
        ]
        if not pending:
            return 0

        mentions = QuestionExtractor(self.gemini).extract(pending)
        self.store.upsert_many(
            "question_mentions",
            "mention_id",
            [mention.model_dump(mode="json") for mention in mentions],
        )
        for source in pending:
            source.extracted = True
            self.store.upsert("sources", "source_id", source.model_dump(mode="json"))
        logger.info(
            "question_extraction_complete",
            extra={"source_count": len(pending), "mention_count": len(mentions)},
        )
        return len(mentions)

    def _build_groups(self) -> list[QuestionGroup]:
        mentions = [
            QuestionMention.model_validate(document)
            for document in self.store.get_all("question_mentions")
            if document.get("source_type") in VERIFIED_SOURCE_TYPES
        ]
        embeddings = self.gemini.embed_texts([mention.question for mention in mentions]) if (
            self.gemini.configured and mentions
        ) else None
        groups = QuestionGrouper().group(mentions, embeddings)
        self.store.upsert_many(
            "question_groups",
            "group_id",
            [group.model_dump(mode="json") for group in groups],
        )
        if groups:
            write_questions_csv(groups, self.config.output_dir)
        return groups

    def process_persisted_sources(self, sources_added: int = 0) -> PipelineRun:
        started = datetime.now(timezone.utc).isoformat()
        run = PipelineRun(
            run_id=uuid.uuid4().hex,
            started_at=started,
            status="running",
            source_mode="persisted_sources",
            sources_added=sources_added,
        )
        self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
        try:
            run.questions_extracted = self._extract_unprocessed()
            groups = self._build_groups()
            run.question_groups = len(groups)

            source_grounded_groups = [group for group in groups if group.example_urls]
            drafts = generate_content_drafts(
                source_grounded_groups,
                self.config.output_dir,
                synthetic_mode=False,
            )
            run.content_drafts = len(drafts)
            if len(drafts) != 3:
                run.warnings.append(
                    "Content drafts were preserved or skipped because three verified, "
                    "source-linked question groups are not available."
                )
            run.status = "partial" if run.warnings else "completed"
            run.finished_at = datetime.now(timezone.utc).isoformat()
            self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
            logger.info(
                "persisted_source_processing_finished",
                extra={
                    "run_id": run.run_id,
                    "sources_added": run.sources_added,
                    "question_groups": run.question_groups,
                    "content_drafts": run.content_drafts,
                },
            )
            return run
        except Exception as error:
            run.status = "failed"
            run.error = "Processing failed. Check protected server logs using the run ID."
            run.finished_at = datetime.now(timezone.utc).isoformat()
            self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
            logger.error(
                "persisted_source_processing_failed",
                extra={"run_id": run.run_id, "exception_type": type(error).__name__},
            )
            raise

    def run(self) -> PipelineRun:
        started = datetime.now(timezone.utc).isoformat()
        run = PipelineRun(
            run_id=uuid.uuid4().hex,
            started_at=started,
            status="running",
        )
        self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
        try:
            ingestion = self.ingest_sources()
            run.source_mode = ingestion["source_mode"]
            run.sources_added = ingestion["sources_added"]
            run.duplicates_skipped = max(
                ingestion["sources_seen"] - ingestion["sources_added"],
                0,
            )
            for warning in ingestion["warnings"]:
                if warning not in run.warnings:
                    run.warnings.append(warning)

            run.questions_extracted = self._extract_unprocessed()
            groups = self._build_groups()
            run.question_groups = len(groups)

            if (
                self.gemini.configured
                and self.config.allow_metered_operations
                and self.config.allow_sov_evaluation
            ):
                visibility_run = run_isolated_sov_evaluation(
                    self.gemini,
                    self.store,
                    self.config.output_dir,
                )
                run.visibility_rows = len(BRANDS) if visibility_run["status"] == "completed" else 0
                if visibility_run["status"] != "completed":
                    run.warnings.append(
                        "The AI visibility measurement was "
                        f"{visibility_run['status']}; no aggregate rows were added."
                    )
            elif self.gemini.configured:
                run.warnings.append(
                    "AI visibility evaluation was skipped because both "
                    "ALLOW_METERED_OPERATIONS and ALLOW_SOV_EVALUATION must be enabled."
                )
                existing_rows = [
                    ShareOfVoiceRow.model_validate(
                        {key: value for key, value in document.items() if key != "row_id"}
                    )
                    for document in self.store.get_all("share_of_voice")
                ]
                if existing_rows:
                    write_share_of_voice_csv(existing_rows, self.config.output_dir)
            else:
                run.warnings.append(
                    "GEMINI_API_KEY is unavailable; share-of-voice evaluation was skipped. "
                    "No model responses or scores were fabricated."
                )
                existing_rows = [
                    ShareOfVoiceRow.model_validate(
                        {key: value for key, value in document.items() if key != "row_id"}
                    )
                    for document in self.store.get_all("share_of_voice")
                ]
                if existing_rows:
                    write_share_of_voice_csv(existing_rows, self.config.output_dir)

            drafts = generate_content_drafts(groups, self.config.output_dir, synthetic_mode=False)
            run.content_drafts = len(drafts)
            if len(drafts) != 3:
                run.warnings.append(
                    "Content drafts were preserved or skipped because three verified, "
                    "source-linked question groups are not available."
                )
            run.status = "partial" if run.warnings else "completed"
            run.finished_at = datetime.now(timezone.utc).isoformat()
            self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
            logger.info(
                "pipeline_finished",
                extra={
                    "run_id": run.run_id,
                    "status": run.status,
                    "source_mode": run.source_mode,
                    "sources_added": run.sources_added,
                    "question_groups": run.question_groups,
                    "visibility_rows": run.visibility_rows,
                },
            )
            return run
        except Exception as error:
            run.status = "failed"
            run.error = "Pipeline failed. Check protected server logs using the run ID."
            run.finished_at = datetime.now(timezone.utc).isoformat()
            self.store.upsert("pipeline_runs", "run_id", run.model_dump(mode="json"))
            logger.error(
                "pipeline_failed",
                extra={"run_id": run.run_id, "exception_type": type(error).__name__},
            )
            raise


def run_pipeline() -> PipelineRun:
    return PipelineRunner().run()
