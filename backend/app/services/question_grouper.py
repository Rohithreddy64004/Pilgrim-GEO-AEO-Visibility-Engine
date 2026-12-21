import hashlib
from html import unescape
import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from difflib import SequenceMatcher

from backend.app.models import QuestionGroup, QuestionMention


_STOP_WORDS = {
    "a", "about", "after", "am", "an", "and", "are", "can", "do", "does", "for",
    "how", "i", "in", "is", "it", "my", "of", "on", "or", "should", "the", "to",
    "what", "when", "why", "with", "would",
}


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", normalize_question(text))
        if token not in _STOP_WORDS and len(token) > 1
    }


def normalize_question(text: str) -> str:
    """Normalize punctuation, casing, and whitespace without rewriting wording."""
    normalized = re.sub(
        r"[^\w]+",
        " ",
        unescape(text).casefold(),
        flags=re.UNICODE,
    )
    return re.sub(r"\s+", " ", normalized).strip()


def _cosine(left: list[float], right: list[float]) -> float:
    denominator = math.sqrt(sum(value * value for value in left)) * math.sqrt(
        sum(value * value for value in right)
    )
    if not denominator or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / denominator


def _lexical_similarity(left: str, right: str) -> float:
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    union = left_tokens | right_tokens
    overlap = len(left_tokens & right_tokens) / len(union) if union else 0.0
    sequence = SequenceMatcher(None, left.casefold(), right.casefold()).ratio()
    return 0.65 * overlap + 0.35 * sequence


def _latest_day(value: str) -> date:
    if not value:
        return date.min
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return date.min


def _distinct_source_count(mentions: list[QuestionMention]) -> int:
    source_ids = {mention.source_id for mention in mentions}
    stackexchange_by_title: dict[str, dict[str, set[str]]] = {}
    for mention in mentions:
        if mention.source_type != "stackexchange":
            continue
        site = mention.site or str(mention.provenance.get("site", ""))
        title = normalize_question(mention.original_title or mention.question)
        if not site or not title:
            continue
        stackexchange_by_title.setdefault(title, {}).setdefault(site, set()).add(
            mention.source_id
        )

    duplicate_source_ids: set[str] = set()
    for sites in stackexchange_by_title.values():
        if len(sites) < 2:
            continue
        primary_site = max(
            sites,
            key=lambda site: (len(sites[site]), site),
        )
        duplicate_source_ids.update(
            source_id
            for site, site_source_ids in sites.items()
            if site != primary_site
            for source_id in site_source_ids
        )
    return len(source_ids - duplicate_source_ids)


class QuestionGrouper:
    def __init__(self, embedding_threshold: float = 0.78, lexical_threshold: float = 0.38) -> None:
        self.embedding_threshold = embedding_threshold
        self.lexical_threshold = lexical_threshold

    def _similarity(
        self,
        left_index: int,
        right_index: int,
        mentions: list[QuestionMention],
        embeddings: list[list[float]] | None,
    ) -> float:
        if embeddings is not None:
            return _cosine(embeddings[left_index], embeddings[right_index])
        return _lexical_similarity(
            mentions[left_index].question,
            mentions[right_index].question,
        )

    def group(
        self,
        mentions: list[QuestionMention],
        embeddings: list[list[float]] | None = None,
        *,
        as_of_date: date | None = None,
    ) -> list[QuestionGroup]:
        if not mentions:
            return []
        if embeddings is not None and len(embeddings) != len(mentions):
            raise ValueError("Embedding count must match question mention count")

        ordered = sorted(
            enumerate(mentions),
            key=lambda item: (item[1].question.casefold(), item[1].source_id),
        )
        clusters: list[list[int]] = []
        for original_index, mention in ordered:
            best_index = -1
            best_similarity = 0.0
            for cluster_index, cluster in enumerate(clusters):
                representative_index = cluster[0]
                similarity = self._similarity(
                    original_index,
                    representative_index,
                    mentions,
                    embeddings,
                )
                threshold = (
                    self.embedding_threshold if embeddings is not None else self.lexical_threshold
                )
                if similarity >= threshold and similarity > best_similarity:
                    best_index = cluster_index
                    best_similarity = similarity
            if best_index < 0:
                clusters.append([original_index])
            else:
                clusters[best_index].append(original_index)

        today = as_of_date or datetime.now(timezone.utc).date()
        groups: list[QuestionGroup] = []
        for cluster in clusters:
            cluster_mentions = [mentions[index] for index in cluster]
            source_ids = {mention.source_id for mention in cluster_mentions}
            distinct_source_count = _distinct_source_count(cluster_mentions)
            question_sources: dict[str, set[str]] = {}
            for mention in cluster_mentions:
                question_sources.setdefault(mention.question, set()).add(mention.source_id)
            canonical_question = sorted(
                question_sources,
                key=lambda question: (-len(question_sources[question]), question.casefold()),
            )[0]
            normalized = " ".join(sorted(_tokens(canonical_question)))
            digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
            latest = max(_latest_day(mention.published_at) for mention in cluster_mentions)
            age_days = max((today - latest).days, 0) if latest != date.min else 36500
            recency_bonus = 30.0 / (30.0 + age_days)
            urls = sorted({mention.source_url for mention in cluster_mentions if mention.source_url})
            variations = sorted(
                {mention.question for mention in cluster_mentions},
                key=str.casefold,
            )
            representative_index = cluster[0]
            merge_similarities = [
                self._similarity(index, representative_index, mentions, embeddings)
                for index in cluster[1:]
            ]
            method = "embedding_cosine" if embeddings is not None else "lexical"
            evidence = [
                (
                    f"Source {mentions[index].source_id} matched the representative question "
                    f"using {method} similarity {similarity:.3f}."
                )
                for index, similarity in zip(cluster[1:], merge_similarities)
            ]
            if not evidence:
                method = "single_source"
                evidence = [
                    f"Source {cluster_mentions[0].source_id} is the only record in this group."
                ]
            source_platforms: dict[str, str] = {}
            for mention in cluster_mentions:
                source_platforms.setdefault(
                    mention.source_id,
                    mention.platform if mention.platform and mention.platform != "unknown"
                    else mention.source_type,
                )
            platform_distribution = dict(
                Counter(source_platforms.values())
            )
            attributions: dict[str, dict[str, str]] = {}
            for mention in cluster_mentions:
                attribution = {
                    "source_id": mention.source_id,
                    "platform": mention.platform,
                    "source_url": mention.source_url,
                }
                for key, value in (
                    ("provider_id", mention.provider_id),
                    ("original_title", mention.original_title),
                    ("site", mention.site),
                    ("published_at", mention.published_at),
                ):
                    if value:
                        attribution[key] = value
                for key in ("author_name", "author_url", "license_name", "license_url", "site"):
                    value = mention.provenance.get(key)
                    if key not in attribution and isinstance(value, str) and value:
                        attribution[key] = value
                if mention.source_url:
                    attributions[mention.source_id] = attribution
            groups.append(
                QuestionGroup(
                    group_id=f"q-{digest}",
                    question=canonical_question,
                    mentions=distinct_source_count,
                    latest_date=latest.isoformat() if latest != date.min else "",
                    example_urls=urls,
                    source_ids=sorted(source_ids),
                    rank_score=distinct_source_count + recency_bonus,
                    question_variations=variations,
                    platform_distribution=dict(sorted(platform_distribution.items())),
                    confidence=(
                        round(min(merge_similarities), 4) if merge_similarities else None
                    ),
                    grouping_method=method,
                    grouping_evidence=evidence,
                    source_attributions=[
                        attributions[source_id] for source_id in sorted(attributions)
                    ],
                )
            )
        return sorted(
            groups,
            key=lambda group: (
                -group.rank_score,
                -group.mentions,
                group.latest_date,
                group.group_id,
            ),
        )
