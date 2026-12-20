from pathlib import Path
from typing import Any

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
    for source in sources:
        reason = exclusion_reason(source)
        if reason is None:
            accepted.append(source)
            continue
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

    accepted_source_ids = {source.source_id for source in accepted}
    persisted_mentions = [
        QuestionMention.model_validate(document)
        for document in store.get_all("question_mentions")
        if document.get("source_id") in accepted_source_ids
        and document.get("source_type") == "stackexchange"
    ]
    groups = QuestionGrouper(lexical_threshold=0.5).group(persisted_mentions)
    store.upsert_many(
        "question_groups",
        "group_id",
        [group.model_dump(mode="json") for group in groups],
    )

    if groups:
        persisted_groups = [
            QuestionGroup.model_validate(document)
            for document in store.get_all("question_groups")
        ]
        write_questions_csv(persisted_groups, output_dir)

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
