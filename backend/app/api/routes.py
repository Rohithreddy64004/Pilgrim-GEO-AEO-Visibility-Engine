import re
import logging
from html import unescape
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Response

from backend.app.config import settings
from backend.app.database import get_store
from backend.app.models import (
    QuestionExclusion,
    QuestionGroup,
    ShareOfVoiceRow,
    VERIFIED_SOURCE_TYPES,
)
from backend.app.services.exports import (
    render_questions_csv,
    render_share_of_voice_csv,
    render_visibility_evidence_csv,
)
from backend.app.services.gemini_service import GeminiService
from backend.app.services.pipeline import PipelineRunner
from backend.app.services.question_scope import SCOPE_RULE_VERSION
from backend.app.services.visibility import BUYER_QUESTIONS, share_percentage
from backend.app.services.visibility_runner import run_isolated_sov_evaluation
from backend.app.security import require_api_auth


logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require_api_auth)])
public_router = APIRouter(tags=["public-read-only"])
_SOURCE_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def _group_has_current_scope(
    group: dict[str, Any],
    sources_by_id: dict[str, dict[str, Any]],
) -> bool:
    has_stackexchange_source = any(
        sources_by_id.get(source_id, {}).get("source_type") == "stackexchange"
        for source_id in group.get("source_ids", [])
    )
    return (
        not has_stackexchange_source
        or group.get("scope_rule_version") == SCOPE_RULE_VERSION
    )


def _verified_content_drafts(store: Any) -> list[dict[str, Any]]:
    source_by_id = {
        source["source_id"]: source
        for source in store.get_all("sources")
        if source.get("source_type") in VERIFIED_SOURCE_TYPES and source.get("source_id")
    }
    groups = [
        group
        for group in store.get_all("question_groups")
        if any(source_id in source_by_id for source_id in group.get("source_ids", []))
        and _group_has_current_scope(group, source_by_id)
    ]
    group_by_source_id: dict[str, list[dict[str, Any]]] = {}
    for group in groups:
        for source_id in group.get("source_ids", []):
            if source_id in source_by_id:
                group_by_source_id.setdefault(source_id, []).append(group)
    source_by_url: dict[str, dict[str, Any]] = {}
    for source in source_by_id.values():
        source_url = source.get("source_url")
        if not source_url:
            continue
        hostname = urlparse(source_url).hostname or ""
        host_site = hostname.split(".", maxsplit=1)[0]
        provenance = source.get("provenance")
        source_site = provenance.get("site") if isinstance(provenance, dict) else None
        current = source_by_url.get(source_url)
        current_provenance = current.get("provenance") if current else None
        current_site = (
            current_provenance.get("site")
            if isinstance(current_provenance, dict)
            else None
        )
        if current is None or (
            source_site == host_site and current_site != host_site
        ):
            source_by_url[source_url] = source
    content_dir = settings.output_dir / "content"
    drafts = []
    for path in sorted(content_dir.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        source_links = _SOURCE_LINK_PATTERN.findall(content)
        referenced_urls = {url for _, url in source_links}
        if not referenced_urls:
            continue
        matched_group = None
        for title, url in source_links:
            source = source_by_url.get(url)
            if source is None:
                continue
            if title.strip().casefold() != unescape(
                str(source.get("original_question", ""))
            ).strip().casefold():
                continue
            for group in group_by_source_id.get(source["source_id"], []):
                valid_urls = {
                    source_by_id[source_id].get("source_url", "")
                    for source_id in group.get("source_ids", [])
                    if source_id in source_by_id
                    and source_by_id[source_id].get("source_url")
                }
                if referenced_urls.issubset(valid_urls):
                    matched_group = group
                    break
            if matched_group is not None:
                break
        if matched_group is None:
            continue
        drafts.append(
            {
                "file": path.name,
                "content": content,
                "sources": sorted(referenced_urls),
            }
        )
    return drafts


def _safe_pipeline_run(run: dict[str, Any]) -> dict[str, Any]:
    result = dict(run)
    result.setdefault("duplicates_skipped", 0)
    if result.get("error"):
        result["error"] = "Execution failed. Consult protected server logs using the run ID."
    if result.get("status") == "partial" and result.get("source_mode") == "groundsocial":
        result["display_label"] = "Historical partial Groundsocial run"
    return result


def _share_row_payload(
    row: ShareOfVoiceRow,
    visibility_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    result = row.model_dump(mode="json")
    run = visibility_runs.get(row.run_id or "")
    if run is None or run.get("status") != "completed":
        citation_status = "legacy_unverified"
    elif row.answers_citing_brand is None:
        citation_status = "metadata_unavailable"
    else:
        citation_status = "verified"
    result["citation_evidence_status"] = citation_status
    if citation_status != "verified":
        result["answers_citing_brand"] = None
    result["share_percent"] = share_percentage(row)
    return result


@router.get("/auth/check")
def check_authentication() -> dict[str, bool]:
    return {"authenticated": True}


@router.get("/ready")
def readiness() -> dict[str, Any]:
    try:
        get_store().ping()
    except Exception as error:
        logger.warning(
            "database_readiness_failed",
            extra={"exception_type": type(error).__name__},
        )
        raise HTTPException(
            status_code=503,
            detail="Persistence service is unavailable.",
        ) from None
    return {
        "status": "ready",
        "checks": {"database": "ready"},
        "storage_mode": settings.storage_mode,
    }


@public_router.get("/dashboard")
def dashboard_metrics() -> dict[str, Any]:
    store = get_store()
    sources = store.get_all("sources")
    valid_source_ids = {
        source["source_id"]
        for source in sources
        if source.get("source_type") in VERIFIED_SOURCE_TYPES and source.get("source_id")
    }
    source_by_id = {
        source["source_id"]: source
        for source in sources
        if source.get("source_id")
    }
    groups = [
        group
        for group in store.get_all("question_groups")
        if any(source_id in valid_source_ids for source_id in group.get("source_ids", []))
        and _group_has_current_scope(group, source_by_id)
    ]
    share_rows = [
        ShareOfVoiceRow.model_validate(
            {key: value for key, value in document.items() if key != "row_id"}
        )
        for document in store.get_all("share_of_voice")
    ]
    runs = sorted(store.get_all("pipeline_runs"), key=lambda item: item.get("started_at", ""))
    verified_drafts = _verified_content_drafts(store)
    visibility_runs = {
        run["run_id"]: run
        for run in store.get_all("visibility_runs")
        if run.get("run_id")
    }
    latest_run = _safe_pipeline_run(runs[-1]) if runs else None
    latest_visibility: list[dict[str, Any]] = []
    if share_rows:
        latest_evaluation = max(
            share_rows,
            key=lambda row: (
                row.evaluated_at or row.run_date,
                row.model,
                row.question_set_version,
            ),
        )
        matching_rows = [
            row
            for row in share_rows
            if (
                row.run_id == latest_evaluation.run_id
                if latest_evaluation.run_id
                else (
                    row.run_date == latest_evaluation.run_date
                    and row.model == latest_evaluation.model
                    and row.question_set_version == latest_evaluation.question_set_version
                )
            )
        ]
        latest_visibility = [
            _share_row_payload(row, visibility_runs) for row in matching_rows
        ]
    source_provenance = store.get_all("ingestion_events")
    source_provenance.sort(key=lambda item: item.get("fetched_at", ""), reverse=True)
    configured_provider_events = [
        event
        for event in source_provenance
        if event.get("provider") == settings.source_provider
    ]
    latest_source_event = configured_provider_events[0] if configured_provider_events else None
    latest_source_metadata = (
        latest_source_event.get("metadata")
        if latest_source_event
        and isinstance(latest_source_event.get("metadata"), dict)
        else {}
    )
    provider_health: dict[str, dict[str, Any]] = {}
    events_by_provider: dict[str, list[dict[str, Any]]] = {}
    for event in source_provenance:
        provider = event.get("provider")
        if isinstance(provider, str) and provider:
            events_by_provider.setdefault(provider, []).append(event)
    for provider, events in events_by_provider.items():
        latest_event = events[0]
        metadata = latest_event.get("metadata", {})
        provider_health[provider] = {
            "event_count": len(events),
            "successful_event_count": sum(
                1 for event in events if event.get("status_code") == 200
            ),
            "failed_event_count": sum(
                1 for event in events if event.get("status_code") != 200
            ),
            "last_fetched_at": latest_event.get("fetched_at"),
            "last_status_code": latest_event.get("status_code"),
            "last_error_code": latest_event.get("error_code"),
            "quota_remaining": (
                metadata.get("quota_remaining")
                if isinstance(metadata, dict)
                else None
            ),
        }
    source_health = {
        "provider": settings.source_provider,
        "event_count": len(configured_provider_events),
        "successful_event_count": sum(
            1
            for event in configured_provider_events
            if event.get("status_code") == 200
        ),
        "failed_event_count": sum(
            1
            for event in configured_provider_events
            if event.get("status_code") != 200
        ),
        "last_fetched_at": (
            latest_source_event.get("fetched_at") if latest_source_event else None
        ),
        "last_status_code": (
            latest_source_event.get("status_code") if latest_source_event else None
        ),
        "last_error_code": (
            latest_source_event.get("error_code") if latest_source_event else None
        ),
        "quota_remaining": latest_source_metadata.get("quota_remaining"),
        "providers": provider_health,
    }
    scheduler_gates_ready = (
        settings.allow_metered_operations and settings.api_auth_configured
    )
    if settings.scheduler_owner == "render_cron":
        scheduler_status = "external_owner"
    elif not settings.scheduler_enabled:
        scheduler_status = "disabled"
    elif not scheduler_gates_ready:
        scheduler_status = "blocked"
    else:
        scheduler_status = "configured"
    last_successful_run = next(
        (
            run
            for run in reversed(runs)
            if run.get("status") == "completed" and run.get("finished_at")
        ),
        None,
    )
    latest_pipeline_run = runs[-1] if runs else None
    scheduler_health = {
        "owner": settings.scheduler_owner,
        "status": scheduler_status,
        "runtime_enabled": (
            settings.scheduler_owner == "apscheduler"
            and settings.scheduler_enabled
            and scheduler_gates_ready
        ),
        "last_run_status": (
            latest_pipeline_run.get("status") if latest_pipeline_run else None
        ),
        "last_run_at": (
            (
                latest_pipeline_run.get("finished_at")
                or latest_pipeline_run.get("started_at")
            )
            if latest_pipeline_run
            else None
        ),
        "last_successful_run_at": (
            last_successful_run.get("finished_at") if last_successful_run else None
        ),
        "last_successful_run_id": (
            last_successful_run.get("run_id") if last_successful_run else None
        ),
    }
    grounded_sources = [
        source for source in sources if source.get("source_type") in VERIFIED_SOURCE_TYPES
    ]
    platform_counts: dict[str, int] = {}
    for source in grounded_sources:
        platforms = source.get("provenance", {}).get("platforms", [source.get("platform", "unknown")])
        for platform in platforms:
            platform_counts[platform] = platform_counts.get(platform, 0) + 1
    persisted_source_types = {
        source["source_type"]
        for source in grounded_sources
        if source.get("source_type") in VERIFIED_SOURCE_TYPES
    }
    if not persisted_source_types:
        data_mode = "No persisted source data"
    elif len(persisted_source_types) > 1:
        data_mode = "Mixed verified public sources"
    else:
        data_mode = {
            "stackexchange": "Stack Exchange",
            "reddit": "Reddit",
            "groundsocial": "Groundsocial",
        }.get(next(iter(persisted_source_types)), "Verified public source")
    grounded_sources.sort(
        key=lambda source: (
            source.get("provenance", {}).get("response_received_at")
            or source.get("provenance", {}).get("fetched_at")
            or source.get("published_at", "")
        ),
        reverse=True,
    )
    recent_sources = []
    for source in grounded_sources[:25]:
        provenance = source.get("provenance", {})
        recent_sources.append(
            {
                "source_id": source.get("source_id"),
                "question": source.get("original_question", ""),
                "provider_id": source.get("provider_id"),
                "platform": source.get("platform", "unknown"),
                "published_at": source.get("published_at", ""),
                "source_url": source.get("source_url", ""),
                "topic": provenance.get("topic"),
                "request_id": provenance.get("request_id"),
                "fetched_at": provenance.get("response_received_at")
                or provenance.get("fetched_at"),
            }
        )
    return {
        "source_count": len(grounded_sources),
        "question_group_count": len(groups),
        "content_draft_count": len(verified_drafts),
        "share_of_voice_row_count": len(share_rows),
        "latest_run": latest_run,
        "pipeline_runs": [
            _safe_pipeline_run(run) for run in reversed(runs[-20:])
        ],
        "latest_share_of_voice": latest_visibility,
        "scheduler_health": scheduler_health,
        "data_mode": data_mode,
        "source_provenance": {
            "provider": settings.source_provider,
            "endpoint": {
                "stackexchange": "https://api.stackexchange.com/2.3/search",
                "reddit": "https://oauth.reddit.com/search",
                "groundsocial": "https://api.groundsocial.dev/v1/prism/audience-questions",
            }.get(settings.source_provider, "Not configured"),
            "platform_counts": platform_counts,
            "recent_queries": source_provenance[:25],
            "recent_sources": recent_sources,
        },
        "source_health": source_health,
        "visibility_note": (
            "Share of voice reflects brand mentions in Gemini-generated answers to a fixed "
            "question set. It is not independently verified real-world market visibility."
        ),
    }


@router.post("/ingestion")
def ingest() -> dict[str, Any]:
    if not settings.allow_metered_operations:
        raise HTTPException(
            status_code=503,
            detail="Live ingestion is disabled. Set ALLOW_METERED_OPERATIONS=true to enable it.",
        )
    return PipelineRunner().ingest_sources()


@public_router.get("/questions")
def question_groups() -> dict[str, Any]:
    store = get_store()
    sources = {
        source["source_id"]: source
        for source in store.get_all("sources")
        if source.get("source_type") in VERIFIED_SOURCE_TYPES and source.get("source_id")
    }
    documents = [
        document
        for document in store.get_all("question_groups")
        if any(source_id in sources for source_id in document.get("source_ids", []))
        and _group_has_current_scope(document, sources)
    ]
    groups = [QuestionGroup.model_validate(document) for document in documents]
    groups.sort(key=lambda group: (-group.rank_score, -group.mentions, group.latest_date))
    exclusions = [
        QuestionExclusion.model_validate(document)
        for document in store.get_all("question_exclusions")
    ]
    result = []
    for group in groups[:30]:
        document = group.model_dump(mode="json")
        document["sources"] = [
            {
                "source_id": source["source_id"],
                "provider_id": source.get("provider_id"),
                "question": source.get("original_question", ""),
                "platform": source.get("platform", "unknown"),
                "published_at": source.get("published_at", ""),
                "source_url": source.get("source_url", ""),
                "provenance": {
                    key: source.get("provenance", {}).get(key)
                    for key in (
                        "topic",
                        "request_id",
                        "response_received_at",
                        "fetched_at",
                        "author_name",
                        "author_url",
                        "license_name",
                        "license_url",
                        "site",
                        "api_terms_url",
                    )
                    if source.get("provenance", {}).get(key) is not None
                },
            }
            for source_id in group.source_ids
            if (source := sources.get(source_id)) is not None
        ]
        result.append(document)
    return {
        "source_record_count": len(sources),
        "selected_group_count": len(groups),
        "excluded_record_count": len(exclusions),
        "exclusions": [
            exclusion.model_dump(mode="json") for exclusion in exclusions
        ],
        "groups": result,
    }


@public_router.get("/exports/questions.csv")
def export_questions_csv() -> Response:
    store = get_store()
    source_by_id = {
        source["source_id"]: source
        for source in store.get_all("sources")
        if source.get("source_type") in VERIFIED_SOURCE_TYPES and source.get("source_id")
    }
    groups = [
        QuestionGroup.model_validate(document)
        for document in store.get_all("question_groups")
        if any(source_id in source_by_id for source_id in document.get("source_ids", []))
        and _group_has_current_scope(document, source_by_id)
    ]
    return Response(
        content=render_questions_csv(groups),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="questions.csv"'},
    )


@public_router.get("/share-of-voice")
def share_of_voice() -> dict[str, Any]:
    store = get_store()
    documents = store.get_all("share_of_voice")
    rows = [
        ShareOfVoiceRow.model_validate(
            {key: value for key, value in document.items() if key != "row_id"}
        )
        for document in documents
    ]
    rows.sort(key=lambda row: (row.run_date, row.model, row.brand.casefold()))
    visibility_runs_by_id = {
        run["run_id"]: run
        for run in store.get_all("visibility_runs")
        if run.get("run_id")
    }
    response_records = store.get_all("visibility_responses")
    responses_by_run: dict[str, list[dict[str, Any]]] = {}
    for record in response_records:
        run_id = record.get("run_id")
        if isinstance(run_id, str):
            responses_by_run.setdefault(run_id, []).append(record)
    runs = sorted(
        store.get_all("visibility_runs"),
        key=lambda item: item.get("started_at", ""),
        reverse=True,
    )[:20]
    run_summaries = []
    for run in runs:
        evidence = sorted(
            responses_by_run.get(run.get("run_id", ""), []),
            key=lambda item: item.get("question_index", 0),
        )
        run_summaries.append(
            {
                **run,
                "question_results": [
                    {
                        "question_index": item.get("question_index", 0),
                        "question_id": item.get("question_id", ""),
                        "question": item.get("question", ""),
                        "answer_status": item.get("answer_status", "legacy_unverified"),
                        "citation_status": item.get(
                            "citation_status",
                            "citation_metadata_unavailable",
                        ),
                        "brands_mentioned": item.get("brands_mentioned", []),
                        "official_cited_brands": item.get("official_cited_brands", []),
                        "citation_domains": item.get("citation_domains", []),
                        "brand_mention_evidence": item.get("brand_mention_evidence", {}),
                        "grounding_sources": item.get("grounding_sources", []),
                        "answer_urls": item.get("answer_urls", item.get("citations", [])),
                        "error_type": item.get("error_type"),
                        "error_code": item.get("error_code"),
                    }
                    for item in evidence
                ],
            }
        )
    return {
        "evaluation_type": "model_generated_recommendations",
        "run_enabled": (
            settings.allow_metered_operations
            and settings.allow_sov_evaluation
            and settings.gemini_configured
        ),
        "attempts_per_question": settings.retry_attempts,
        "max_request_attempts": len(BUYER_QUESTIONS) * settings.retry_attempts,
        "runs": run_summaries,
        "note": (
            "These generated recommendations are not independently verified real-world market "
            "visibility or product efficacy. Official-site citations require Gemini citation "
            "metadata and an exact official-domain match; URLs in answer text alone are not citations."
        ),
        "rows": [
            _share_row_payload(row, visibility_runs_by_id) for row in rows
        ],
    }


@public_router.get("/exports/share-of-voice-evidence.csv")
def export_share_of_voice_evidence_csv() -> Response:
    return Response(
        content=render_visibility_evidence_csv(
            get_store().get_all("visibility_responses")
        ),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="share_of_voice_evidence.csv"'
        },
    )


@router.post("/share-of-voice/run")
def execute_isolated_share_of_voice() -> dict[str, Any]:
    if not settings.allow_metered_operations:
        raise HTTPException(
            status_code=503,
            detail=(
                "Metered operations are disabled. Set ALLOW_METERED_OPERATIONS=true "
                "to enable provider requests."
            ),
        )
    if not settings.allow_sov_evaluation:
        raise HTTPException(
            status_code=503,
            detail=(
                "The isolated SOV runner is disabled. Set ALLOW_SOV_EVALUATION=true "
                "as a separate explicit gate."
            ),
        )
    if not settings.gemini_configured:
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is unavailable; no evaluation was started.",
        )
    gemini = GeminiService(
        settings.gemini_api_key,
        model=settings.gemini_model,
        embedding_model=settings.gemini_embedding_model,
        retry_attempts=settings.retry_attempts,
    )
    return run_isolated_sov_evaluation(gemini, get_store(), settings.output_dir)


@public_router.get("/exports/share-of-voice.csv")
def export_share_of_voice_csv() -> Response:
    rows = [
        ShareOfVoiceRow.model_validate(
            {key: value for key, value in document.items() if key != "row_id"}
        )
        for document in get_store().get_all("share_of_voice")
    ]
    return Response(
        content=render_share_of_voice_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="share_of_voice.csv"'},
    )


@public_router.get("/content")
def content_drafts() -> dict[str, Any]:
    return {"drafts": _verified_content_drafts(get_store())}


@router.post("/pipeline/run")
def execute_pipeline() -> dict[str, Any]:
    if not settings.allow_metered_operations:
        raise HTTPException(
            status_code=503,
            detail=(
                "Live pipeline execution is disabled. "
                "Set ALLOW_METERED_OPERATIONS=true to enable it."
            ),
        )
    run = PipelineRunner().run()
    return run.model_dump(mode="json")
