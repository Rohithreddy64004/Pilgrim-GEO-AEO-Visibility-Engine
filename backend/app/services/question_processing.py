from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from backend.app.database import DataStore
from backend.app.models import (
    QuestionExclusion,
    QuestionGroup,
    QuestionMention,
    SourceDiscussion,
)
from backend.app.services.exports import write_questions_csv
from backend.app.services.question_extractor import QuestionExtractor
from backend.app.services.question_grouper import QuestionGrouper
from backend.app.services.question_scope import SCOPE_RULE_VERSION, exclusion_reason


def process_persisted_stackexchange_questions(
    store: DataStore,
    output_dir: Path,
) -> dict[str, Any]:
    """Run source-exact extraction and conservative grouping without provider calls."""
    sources = [
        SourceDiscussion.model_validate(document)
        for document in store.get_all("sources")
        if document.get("source_type") == "stackexchange"
    ]
    if not sources:
        return {
            "source_records_processed": 0,
            "questions_extracted": 0,
            "question_mentions_persisted": 0,
            "groups_created": 0,
            "exclusions_recorded": 0,
            "exclusions_persisted": 0,
            "groups": [],
            "exclusions": [],
        }

    accepted: list[SourceDiscussion] = []
    exclusions: list[QuestionExclusion] = []

    def record_exclusion(source: SourceDiscussion, reason: str) -> None:
        site = source.provenance.get("site")
        exclusions.append(
            QuestionExclusion(
                exclusion_id=source.source_id,
                source_id=source.source_id,
                provider_id=source.provider_id,
                original_title=source.title,
                source_url=source.source_url,
                site=site if isinstance(site, str) else "",
                published_at=source.published_at,
                reason=reason,
                rule_version=SCOPE_RULE_VERSION,
            )
        )

    sources_by_url: dict[str, list[SourceDiscussion]] = {}
    sources_without_url: list[SourceDiscussion] = []
    for source in sources:
        if source.source_url:
            sources_by_url.setdefault(source.source_url, []).append(source)
        else:
            sources_without_url.append(source)

    unique_sources = list(sources_without_url)
    for source_url, duplicates in sources_by_url.items():
        host_site = (urlparse(source_url).hostname or "").split(".", maxsplit=1)[0]
        duplicates.sort(
            key=lambda source: (
                source.provenance.get("site") != host_site,
                source.source_id,
            )
        )
        unique_sources.append(duplicates[0])
        for duplicate in duplicates[1:]:
            record_exclusion(
                duplicate,
                "Duplicate source URL; retained the canonical record and excluded this alias from grouping.",
            )

    for source in unique_sources:
        reason = exclusion_reason(source)
        if reason is None:
            accepted.append(source)
            continue
        record_exclusion(source, reason)

    mentions = QuestionExtractor().extract_source_titles(accepted)
    mentions_persisted = store.upsert_many(
        "question_mentions",
        "mention_id",
        [mention.model_dump(mode="json") for mention in mentions],
    )
    exclusions_persisted = store.upsert_many(
        "question_exclusions",
        "exclusion_id",
        [exclusion.model_dump(mode="json") for exclusion in exclusions],
    )

    for source in sources:
        source.extracted = True
        store.upsert("sources", "source_id", source.model_dump(mode="json"))

    persisted_mentions = [
        QuestionMention.model_validate(mention.model_dump(mode="json"))
        for mention in mentions
    ]
    groups = [
        group.model_copy(update={"scope_rule_version": SCOPE_RULE_VERSION})
        for group in QuestionGrouper(lexical_threshold=0.5).group(persisted_mentions)
    ]
    store.upsert_many(
        "question_groups",
        "group_id",
        [group.model_dump(mode="json") for group in groups],
    )

    write_questions_csv(groups, output_dir)

    return {
        "source_records_processed": len(sources),
        "questions_extracted": len(mentions),
        "question_mentions_persisted": mentions_persisted,
        "groups_created": len(groups),
        "exclusions_recorded": len(exclusions),
        "exclusions_persisted": exclusions_persisted,
        "groups": [group.model_dump(mode="json") for group in groups],
        "exclusions": [
            {
                "source_id": exclusion.source_id,
                "original_title": exclusion.original_title,
                "reason": exclusion.reason,
            }
            for exclusion in exclusions
        ],
    }
