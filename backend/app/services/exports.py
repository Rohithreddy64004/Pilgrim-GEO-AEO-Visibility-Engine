import csv
import json
from io import StringIO
from pathlib import Path
from typing import Iterable

from backend.app.models import QuestionGroup, ShareOfVoiceRow


QUESTION_COLUMNS = ("group_id", "question", "mentions", "latest_date", "example_urls")
SHARE_COLUMNS = ("run_date", "model", "brand", "answers_mentioning", "total_questions")
SHARE_EVIDENCE_COLUMNS = (
    "run_id",
    "question_id",
    "question_set_version",
    "question_index",
    "model",
    "evaluated_at",
    "question",
    "answer_status",
    "brands_mentioned",
    "citation_status",
    "official_cited_brands",
    "citation_domains",
    "brand_mention_evidence",
    "source_urls",
    "other_urls",
    "grounding_metadata_available",
    "grounding_metadata",
    "citation_metadata",
    "answer_text",
    "finish_reason",
    "error_type",
    "error_code",
)


def render_questions_csv(groups: Iterable[QuestionGroup]) -> str:
    ranked_groups = sorted(
        groups,
        key=lambda group: (-group.rank_score, -group.mentions, group.latest_date),
    )[:30]
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=QUESTION_COLUMNS)
    writer.writeheader()
    for group in ranked_groups:
        writer.writerow(
            {
                "group_id": group.group_id,
                "question": group.question,
                "mentions": group.mentions,
                "latest_date": group.latest_date,
                "example_urls": " | ".join(group.example_urls),
            }
        )
    return buffer.getvalue()


def write_questions_csv(groups: Iterable[QuestionGroup], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "questions.csv"
    path.write_text(render_questions_csv(groups), encoding="utf-8", newline="")
    return path


def render_share_of_voice_csv(rows: Iterable[ShareOfVoiceRow]) -> str:
    sorted_rows = sorted(
        rows,
        key=lambda row: (row.run_date, row.model, row.brand.casefold()),
    )
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=SHARE_COLUMNS)
    writer.writeheader()
    for row in sorted_rows:
        writer.writerow(
            {
                "run_date": row.run_date,
                "model": row.model,
                "brand": row.brand,
                "answers_mentioning": row.answers_mentioning,
                "total_questions": row.total_questions,
            }
        )
    return buffer.getvalue()


def write_share_of_voice_csv(
    rows: Iterable[ShareOfVoiceRow],
    output_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "share_of_voice.csv"
    path.write_text(render_share_of_voice_csv(rows), encoding="utf-8", newline="")
    return path


def render_visibility_evidence_csv(records: Iterable[dict]) -> str:
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=SHARE_EVIDENCE_COLUMNS)
    writer.writeheader()
    sorted_records = sorted(
        records,
        key=lambda item: (
            item.get("evaluated_at") or "",
            item.get("run_id") or "",
            item.get("question_index") or 0,
        ),
    )
    for record in sorted_records:
        legacy_urls = record.get("citations", [])
        answer_urls = record.get("answer_urls", legacy_urls)
        answer_status = record.get("answer_status", "legacy_unverified")
        citation_status = record.get("citation_status")
        if citation_status is None:
            citation_status = (
                "legacy_unverified"
                if answer_status == "legacy_unverified"
                else "citation_metadata_unavailable"
            )
        writer.writerow(
            {
                "run_id": record.get("run_id", ""),
                "question_id": record.get("question_id", ""),
                "question_set_version": record.get("question_set_version", ""),
                "question_index": record.get("question_index", ""),
                "model": record.get("model", ""),
                "evaluated_at": record.get("evaluated_at", ""),
                "question": record.get("question", ""),
                "answer_status": answer_status,
                "brands_mentioned": json.dumps(
                    record.get("brands_mentioned", []),
                    ensure_ascii=False,
                ),
                "citation_status": citation_status,
                "official_cited_brands": json.dumps(
                    record.get("official_cited_brands", []),
                    ensure_ascii=False,
                ),
                "citation_domains": json.dumps(
                    record.get("citation_domains", []),
                    ensure_ascii=False,
                ),
                "brand_mention_evidence": json.dumps(
                    record.get("brand_mention_evidence", {}),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "source_urls": json.dumps(
                    record.get("grounding_sources", []),
                    ensure_ascii=False,
                ),
                "other_urls": json.dumps(answer_urls, ensure_ascii=False),
                "grounding_metadata_available": str(
                    record.get("grounding_metadata_available", False)
                ).lower(),
                "grounding_metadata": json.dumps(
                    record.get("grounding_metadata"),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "citation_metadata": json.dumps(
                    record.get("citation_metadata"),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "answer_text": record.get("answer_text", record.get("answer", "")) or "",
                "finish_reason": record.get("finish_reason", ""),
                "error_type": record.get("error_type", ""),
                "error_code": record.get("error_code", ""),
            }
        )
    return buffer.getvalue()


def write_visibility_evidence_csv(
    records: Iterable[dict],
    output_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "share_of_voice_evidence.csv"
    path.write_text(
        render_visibility_evidence_csv(records),
        encoding="utf-8",
        newline="",
    )
    return path
