import hashlib
import json
import uuid
from collections.abc import Mapping
from typing import Any

from backend.app.config import Settings, settings
from backend.app.database import DataStore, get_store
from backend.app.services.groundsocial_client import (
    GroundsocialClient,
    normalize_audience_questions,
)
from backend.app.services.pipeline import PipelineRunner


RECOVERY_TOPIC = "hair fall and hair growth"


def _response_metadata(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        return {}
    return {
        key: payload[key]
        for key in ("request_id", "credits_used", "credits_remaining")
        if key in payload
    }


def run_controlled_recovery(
    config: Settings = settings,
    store: DataStore | None = None,
    client: GroundsocialClient | None = None,
    preflight_verified: bool = False,
) -> dict[str, Any]:
    if not config.groundsocial_configured:
        raise RuntimeError("GROUNDSOCIAL_API_KEY is required for controlled recovery.")

    persistence = store or get_store()
    if not preflight_verified:
        persistence.ping()
    groundsocial = client or GroundsocialClient(config=config)

    response = groundsocial.fetch_topic_raw_once(RECOVERY_TOPIC)
    response_id = uuid.uuid4().hex
    request_provenance = {
        "provider": "groundsocial",
        "method": "GET",
        "endpoint": response.endpoint,
        "query_params": {"topic": RECOVERY_TOPIC},
        "requested_at": response.requested_at,
        "received_at": response.received_at,
        "status_code": response.status_code,
        "response_headers": response.response_headers,
    }
    raw_document = {
        "response_id": response_id,
        "provider": "groundsocial",
        "request_provenance": request_provenance,
        "raw_response_text": response.body,
    }
    persistence.upsert("groundsocial_raw_responses", "response_id", raw_document)

    persisted_raw = next(
        (
            document
            for document in persistence.get_all("groundsocial_raw_responses")
            if document.get("response_id") == response_id
        ),
        None,
    )
    if persisted_raw is None or persisted_raw.get("raw_response_text") != response.body:
        raise RuntimeError("MongoDB did not confirm persistence of the complete Groundsocial response.")

    try:
        payload = json.loads(response.body)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            "The complete Groundsocial response was persisted, but its body was not valid JSON."
        ) from error

    discussions = normalize_audience_questions(
        payload,
        topic=RECOVERY_TOPIC,
        fetched_at=response.received_at,
    )
    if not discussions:
        raise RuntimeError(
            "The complete Groundsocial response was persisted but contained no source records."
        )

    metadata = _response_metadata(payload)
    request_id = metadata.get("request_id") or response.response_headers.get("x-request-id")
    for discussion in discussions:
        discussion.provenance.update(
            {
                "request_id": request_id,
                "request_method": "GET",
                "request_endpoint": response.endpoint,
                "request_parameters": {"topic": RECOVERY_TOPIC},
                "request_started_at": response.requested_at,
                "response_received_at": response.received_at,
                "response_id": response_id,
                "credits_used": metadata.get("credits_used"),
                "credits_remaining": metadata.get("credits_remaining"),
            }
        )

    source_documents = [discussion.model_dump(mode="json") for discussion in discussions]
    sources_added = persistence.upsert_many("sources", "source_id", source_documents)
    persisted_source_ids = {
        document.get("source_id")
        for document in persistence.get_all("sources")
        if document.get("source_type") == "groundsocial"
    }
    requested_source_ids = {discussion.source_id for discussion in discussions}
    if not requested_source_ids.issubset(persisted_source_ids):
        raise RuntimeError("MongoDB did not confirm persistence of every normalized source record.")

    event_id = hashlib.sha256(f"{response_id}|{response.received_at}".encode("utf-8")).hexdigest()
    event = {
        "event_id": event_id,
        "provider": "groundsocial",
        "endpoint": response.endpoint,
        "topic": RECOVERY_TOPIC,
        "fetched_at": response.received_at,
        "status_code": response.status_code,
        "result_count": len(discussions),
        "error_code": None,
        "request_id": request_id,
        "credits_used": metadata.get("credits_used"),
        "credits_remaining": metadata.get("credits_remaining"),
        "metadata": {
            **metadata,
            "request_id": request_id,
            "response_id": response_id,
            "request_parameters": {"topic": RECOVERY_TOPIC},
        },
    }
    persistence.upsert("ingestion_events", "event_id", event)

    raw_document.update(
        {
            "request_id": request_id,
            "credits_used": metadata.get("credits_used"),
            "credits_remaining": metadata.get("credits_remaining"),
            "normalized_record_count": len(discussions),
            "persisted_source_ids": sorted(requested_source_ids),
        }
    )
    persistence.upsert("groundsocial_raw_responses", "response_id", raw_document)

    pipeline_run = PipelineRunner(config=config, store=persistence).process_persisted_sources(
        sources_added=sources_added
    )
    return {
        "api_status": response.status_code,
        "credits_used": metadata.get("credits_used"),
        "credits_remaining": metadata.get("credits_remaining"),
        "request_id": request_id,
        "records_received": len(discussions),
        "records_persisted": len(requested_source_ids),
        "records_added": sources_added,
        "question_groups": pipeline_run.question_groups,
        "drafts_generated": pipeline_run.content_drafts,
        "pipeline_run_id": pipeline_run.run_id,
        "raw_response_id": response_id,
    }
