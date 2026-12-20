from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import uuid

from backend.app.database import DataStore
from backend.app.models import ShareOfVoiceRow, VisibilityAnswerRecord, VisibilityRun
from backend.app.services.exports import (
    write_share_of_voice_csv,
    write_visibility_evidence_csv,
)
from backend.app.services.gemini_service import GeminiService
from backend.app.services.visibility import (
    BUYER_QUESTIONS,
    QUESTION_SET_VERSION,
    VisibilityEvaluator,
)


_QUESTION_STATUS_FIELDS = (
    "question_index",
    "question",
    "answer_status",
    "citation_status",
    "brands_mentioned",
    "official_cited_brands",
    "grounding_sources",
    "answer_urls",
    "error_type",
    "error_code",
)


def _update_run_counts(run: VisibilityRun, records: list[dict[str, Any]]) -> None:
    counts = Counter(record["answer_status"] for record in records)
    run.successful_questions = counts["success"]
    run.failed_questions = counts["failed"]
    run.empty_questions = counts["empty"]
    run.refused_questions = counts["refused"]
    run.incomplete_questions = counts["incomplete"]


def _question_results(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {field: record[field] for field in _QUESTION_STATUS_FIELDS}
        for record in sorted(records, key=lambda item: item["question_index"])
    ]


def run_isolated_sov_evaluation(
    gemini: GeminiService,
    store: DataStore,
    output_dir: Path,
) -> dict[str, Any]:
    """Run only the fixed AI visibility evaluation and persist each question result."""
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    run = VisibilityRun(
        run_id=run_id,
        run_date=started_at[:10],
        started_at=started_at,
        model=gemini.model,
        question_set_version=QUESTION_SET_VERSION,
        status="running",
        expected_questions=len(BUYER_QUESTIONS),
    )
    store.upsert("visibility_runs", "run_id", run.model_dump(mode="json"))
    records: list[dict[str, Any]] = []

    def persist_response(record: dict[str, Any]) -> None:
        answer = VisibilityAnswerRecord.model_validate(record)
        store.upsert(
            "visibility_responses",
            "response_id",
            answer.model_dump(mode="json"),
        )
        records.append(record)
        _update_run_counts(run, records)
        store.upsert("visibility_runs", "run_id", run.model_dump(mode="json"))

    evaluator = VisibilityEvaluator(gemini)
    evaluated_at = started_at
    records = evaluator.evaluate_questions(
        run_id=run_id,
        evaluated_at=evaluated_at,
        on_response=persist_response,
    )
    rows = evaluator.aggregate(records, run_id=run_id, evaluated_at=evaluated_at)

    if rows:
        store.upsert_many(
            "share_of_voice",
            "row_id",
            [
                {
                    **row.model_dump(mode="json"),
                    "row_id": f"{row.run_id}|{row.brand}",
                }
                for row in rows
            ],
        )
        all_rows = [
            ShareOfVoiceRow.model_validate(
                {key: value for key, value in document.items() if key != "row_id"}
            )
            for document in store.get_all("share_of_voice")
        ]
        write_share_of_voice_csv(all_rows, output_dir)
        run.status = "completed"
    else:
        run.status = "partial" if run.successful_questions else "failed"

    write_visibility_evidence_csv(store.get_all("visibility_responses"), output_dir)
    run.finished_at = datetime.now(timezone.utc).isoformat()
    store.upsert("visibility_runs", "run_id", run.model_dump(mode="json"))
    return {
        **run.model_dump(mode="json"),
        "question_results": _question_results(records),
        "aggregate_written": bool(rows),
    }
