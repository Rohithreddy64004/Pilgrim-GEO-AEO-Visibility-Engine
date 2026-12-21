import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from backend.app.models import ShareOfVoiceRow


logger = logging.getLogger(__name__)

QUESTION_SET_VERSION = "hair-buyer-questions-v1"
BUYER_QUESTION_RECORDS = (
    ("q01", "What should I consider when choosing a hair-care routine for hair shedding?"),
    ("q02", "How can I compare hair-growth products without relying on exaggerated promises?"),
    ("q03", "What questions should I ask a qualified professional about persistent hair loss?"),
    ("q04", "What should I look for when choosing a shampoo for a sensitive scalp?"),
    ("q05", "How can I track whether a change in my hair-care routine suits me?"),
    ("q06", "What information is useful to record when I notice increased hair shedding?"),
    ("q07", "How do I evaluate claims made by hair oils and scalp products?"),
    ("q08", "What are practical ways to simplify a hair-care routine?"),
)
BUYER_QUESTIONS = tuple(question for _, question in BUYER_QUESTION_RECORDS)
BRANDS = (
    "Pilgrim",
    "Minimalist",
    "Mamaearth",
    "The Derma Co",
    "Plum",
    "WOW Skin Science",
)

# Citation matching is restricted to these registrable domains and their subdomains.
BRAND_OFFICIAL_DOMAINS = {
    "Pilgrim": ("pilgrim.in",),
    "Minimalist": ("beminimalist.co",),
    "Mamaearth": ("mamaearth.in",),
    "The Derma Co": ("thedermaco.com",),
    "Plum": ("plumgoodness.com",),
    "WOW Skin Science": ("wowskinscience.com",),
}

URL_PATTERN = re.compile(r"https?://[^\s<>\])}]+", re.IGNORECASE)
_EXPLICIT_BRAND_CONTEXT = re.compile(
    r"\b(?:brand|company|official(?:\s+website|\s+site)?|website|retailer|"
    r"sold\s+by|made\s+by)\b",
    re.IGNORECASE,
)
_REFUSAL_REASONS = {
    "SAFETY",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "MODEL_ARMOR",
    "JAILBREAK",
}

_BRAND_PATTERNS = {
    "Pilgrim": re.compile(r"\bPilgrim\b", re.IGNORECASE),
    "Minimalist": re.compile(r"\bMinimalist\b", re.IGNORECASE),
    "Mamaearth": re.compile(r"\bMamaearth\b", re.IGNORECASE),
    "The Derma Co": re.compile(r"\bThe\s+Derma\s+Co\b|\bDerma\s+Co\b", re.IGNORECASE),
    "Plum": re.compile(r"\bPlum\b|\bPlum\s+Goodness\b", re.IGNORECASE),
    "WOW Skin Science": re.compile(r"\bWOW\s+Skin\s+Science\b", re.IGNORECASE),
}
_CONTEXT_REQUIRED = {"Pilgrim", "Minimalist", "Plum"}


class SOVProvider(Protocol):
    configured: bool
    model: str

    def generate_content_response(self, prompt: str) -> Any:
        ...


def _field(value: Any, name: str) -> Any:
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def _model_dump(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        serialized = dump(mode="json", exclude_none=True)
        return serialized if isinstance(serialized, dict) else None
    return None


def _enum_name(value: Any) -> str | None:
    if value is None:
        return None
    enum_value = getattr(value, "value", value)
    return str(enum_value).rsplit(".", 1)[-1].upper()


def _valid_http_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip().rstrip(".,;:!?")
    parsed = urlparse(candidate)
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        return None
    return candidate


def extract_answer_urls(answer: str) -> list[str]:
    """Extract URLs printed in answer text; these are not treated as citations."""
    if not isinstance(answer, str):
        return []
    urls: list[str] = []
    for match in URL_PATTERN.findall(answer):
        url = _valid_http_url(match)
        if url and url not in urls:
            urls.append(url)
    return urls


def extract_cited_urls(answer: str) -> list[str]:
    """Backward-compatible name for answer-text URLs, not verified citations."""
    return extract_answer_urls(answer)


def _host_matches_domain(host: str, domain: str) -> bool:
    normalized_host = host.casefold().rstrip(".")
    normalized_domain = domain.casefold().rstrip(".")
    return normalized_host == normalized_domain or normalized_host.endswith(
        f".{normalized_domain}"
    )


def brands_cited_in_urls(urls: list[str]) -> set[str]:
    cited: set[str] = set()
    for url in urls:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            continue
        for brand, domains in BRAND_OFFICIAL_DOMAINS.items():
            if any(_host_matches_domain(host, domain) for domain in domains):
                cited.add(brand)
    return cited


def _has_brand_context(answer: str, start: int, end: int, brand: str) -> bool:
    left_boundary = max(
        answer.rfind(mark, 0, start) for mark in (".", "!", "?", "\n")
    )
    right_candidates = [
        position
        for mark in (".", "!", "?", "\n")
        if (position := answer.find(mark, end)) >= 0
    ]
    right_boundary = min(right_candidates) if right_candidates else len(answer)
    context_start = max(left_boundary + 1, start - 50)
    context_end = min(right_boundary, end + 50)
    context = answer[context_start:context_end]
    if _EXPLICIT_BRAND_CONTEXT.search(context):
        return True
    escaped_brand = re.escape(brand)
    if re.search(rf"\b{escaped_brand}['’]s\b", context, flags=re.IGNORECASE):
        return True
    return bool(
        re.search(
            rf"\b(?:by|from)\s+(?:the\s+)?{escaped_brand}\b",
            context,
            flags=re.IGNORECASE,
        )
    )


def brands_mentioned(answer: str) -> set[str]:
    if not isinstance(answer, str):
        return set()
    searchable_answer = URL_PATTERN.sub(" ", answer)
    mentioned: set[str] = set()
    for brand, pattern in _BRAND_PATTERNS.items():
        if brand == "Plum" and re.search(
            r"\bPlum\s+Goodness\b",
            searchable_answer,
            flags=re.IGNORECASE,
        ):
            mentioned.add(brand)
            continue
        for match in pattern.finditer(searchable_answer):
            if brand not in _CONTEXT_REQUIRED or _has_brand_context(
                searchable_answer,
                match.start(),
                match.end(),
                brand,
            ):
                mentioned.add(brand)
                break
    return mentioned


def brand_mention_evidence(answer: str, brands: set[str]) -> dict[str, list[str]]:
    evidence: dict[str, list[str]] = {}
    searchable_answer = URL_PATTERN.sub(" ", answer)
    for brand in sorted(brands):
        pattern = _BRAND_PATTERNS[brand]
        match = pattern.search(searchable_answer)
        if match is None:
            continue
        start = max(0, match.start() - 60)
        end = min(len(searchable_answer), match.end() + 60)
        snippet = re.sub(r"\s+", " ", searchable_answer[start:end]).strip()
        if snippet:
            evidence[brand] = [snippet]
    return evidence


def _citation_evidence(candidate: Any) -> tuple[
    bool,
    dict[str, Any] | None,
    dict[str, Any] | None,
    list[dict[str, str]],
]:
    grounding = _field(candidate, "grounding_metadata")
    citation = _field(candidate, "citation_metadata")
    grounding_dump = _model_dump(grounding)
    citation_dump = _model_dump(citation)
    available = grounding is not None or citation is not None
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def add_source(source: Any, source_type: str) -> None:
        url = _valid_http_url(_field(source, "uri"))
        if not url or url in seen_urls:
            return
        seen_urls.add(url)
        record = {"url": url, "source_type": source_type}
        title = _field(source, "title")
        if isinstance(title, str) and title:
            record["title"] = title
        domain = _field(source, "domain")
        if isinstance(domain, str) and domain:
            record["domain"] = domain
        sources.append(record)

    if grounding is not None:
        for chunk in _field(grounding, "grounding_chunks") or []:
            add_source(_field(chunk, "web"), "grounding_web")
            add_source(_field(chunk, "retrieved_context"), "grounding_retrieval")
    if citation is not None:
        for item in _field(citation, "citations") or []:
            add_source(item, "citation_metadata")

    return available, grounding_dump, citation_dump, sources


def _citation_status(
    metadata_available: bool,
    grounding_sources: list[dict[str, str]],
    answer_urls: list[str],
    official_brands: set[str],
) -> str:
    if not metadata_available:
        return "citation_metadata_unavailable"
    if official_brands:
        return "official_brand_website_cited"
    if grounding_sources or answer_urls:
        return "other_url_present"
    return "no_citation"


def _answer_record(
    response: Any,
    *,
    run_id: str,
    question_id: str,
    question_index: int,
    question: str,
    model: str,
    evaluated_at: str,
) -> dict[str, Any]:
    candidates = _field(response, "candidates") or []
    candidate = candidates[0] if candidates else None
    prompt_feedback = _field(response, "prompt_feedback")
    block_reason = _enum_name(_field(prompt_feedback, "block_reason"))
    finish_reason = _enum_name(_field(candidate, "finish_reason"))
    text = _field(response, "text")
    answer_text = text.strip() if isinstance(text, str) and text.strip() else None

    if block_reason and block_reason != "BLOCKED_REASON_UNSPECIFIED":
        answer_status = "refused"
    elif finish_reason in _REFUSAL_REASONS:
        answer_status = "refused"
    elif answer_text is None:
        answer_status = "empty"
    elif candidate is not None and finish_reason == "STOP":
        answer_status = "success"
    else:
        answer_status = "incomplete"

    metadata_available, grounding_dump, citation_dump, grounding_sources = (
        _citation_evidence(candidate)
    )
    answer_urls = extract_answer_urls(answer_text or "")
    official_brands = brands_cited_in_urls(
        [source["url"] for source in grounding_sources]
    )
    citation_domains = sorted(
        {
            parsed.hostname.casefold()
            for source in grounding_sources
            if (parsed := urlparse(source["url"])).hostname
        }
    )
    mentions = (
        sorted(brands_mentioned(answer_text))
        if answer_status == "success" and answer_text is not None
        else []
    )
    usage_dump = _model_dump(_field(response, "usage_metadata"))
    model_version = _field(response, "model_version")
    provider_response_id = _field(response, "response_id")

    return {
        "response_id": f"{run_id}|{question_index}",
        "run_id": run_id,
        "question_id": question_id,
        "question_set_version": QUESTION_SET_VERSION,
        "question_index": question_index,
        "question": question,
        "model": model,
        "evaluated_at": evaluated_at,
        "answer_status": answer_status,
        "answer_text": answer_text,
        "provider_response_id": (
            provider_response_id if isinstance(provider_response_id, str) else None
        ),
        "brands_mentioned": mentions,
        "grounding_metadata_available": metadata_available,
        "grounding_metadata": grounding_dump,
        "citation_metadata": citation_dump,
        "grounding_sources": grounding_sources,
        "answer_urls": answer_urls,
        "official_cited_brands": sorted(official_brands),
        "citation_domains": citation_domains,
        "brand_mention_evidence": brand_mention_evidence(answer_text or "", mentions),
        "citation_status": _citation_status(
            metadata_available,
            grounding_sources,
            answer_urls,
            official_brands,
        ),
        "finish_reason": finish_reason,
        "model_version": model_version if isinstance(model_version, str) else None,
        "usage_metadata": usage_dump,
        "error_type": None,
        "error_code": None,
    }


def _failed_answer_record(
    error: Exception,
    *,
    run_id: str,
    question_id: str,
    question_index: int,
    question: str,
    model: str,
    evaluated_at: str,
) -> dict[str, Any]:
    code = getattr(error, "code", None)
    safe_code = str(code) if isinstance(code, (str, int)) else None
    logger.warning(
        "visibility_question_failed",
        extra={
            "run_id": run_id,
            "question_id": question_id,
            "question_index": question_index,
            "error_type": type(error).__name__,
            "error_code": safe_code,
        },
    )
    return {
        "response_id": f"{run_id}|{question_index}",
        "run_id": run_id,
        "question_id": question_id,
        "question_set_version": QUESTION_SET_VERSION,
        "question_index": question_index,
        "question": question,
        "model": model,
        "evaluated_at": evaluated_at,
        "answer_status": "failed",
        "answer_text": None,
        "provider_response_id": None,
        "brands_mentioned": [],
        "grounding_metadata_available": False,
        "grounding_metadata": None,
        "citation_metadata": None,
        "grounding_sources": [],
        "answer_urls": [],
        "official_cited_brands": [],
        "citation_domains": [],
        "brand_mention_evidence": {},
        "citation_status": "citation_metadata_unavailable",
        "finish_reason": None,
        "model_version": None,
        "usage_metadata": None,
        "error_type": type(error).__name__,
        "error_code": safe_code,
    }


def calculate_share_rows(
    answers: list[str],
    model: str,
    run_date: str | None = None,
    *,
    run_id: str | None = None,
    evaluated_at: str | None = None,
    cited_brands_by_answer: list[set[str]] | None = None,
    citation_metadata_available: bool | None = None,
) -> list[ShareOfVoiceRow]:
    if not answers:
        raise ValueError("Share-of-voice rows require at least one successful answer.")
    if cited_brands_by_answer is not None and len(cited_brands_by_answer) != len(answers):
        raise ValueError("Citation evidence count must match the successful answer count.")

    date_value = run_date or datetime.now(timezone.utc).date().isoformat()
    counts: Counter[str] = Counter()
    citation_counts: Counter[str] = Counter()
    for index, answer in enumerate(answers):
        counts.update(brands_mentioned(answer))
        if cited_brands_by_answer is not None:
            citation_counts.update(cited_brands_by_answer[index])

    citations_available = (
        cited_brands_by_answer is not None
        if citation_metadata_available is None
        else citation_metadata_available
    )
    return [
        ShareOfVoiceRow(
            run_date=date_value,
            model=model,
            brand=brand,
            answers_mentioning=counts[brand],
            total_questions=len(answers),
            question_set_version=QUESTION_SET_VERSION,
            run_id=run_id,
            evaluated_at=evaluated_at,
            answers_citing_brand=citation_counts[brand] if citations_available else None,
        )
        for brand in BRANDS
    ]


def share_percentage(row: ShareOfVoiceRow) -> float | None:
    if row.total_questions <= 0:
        return None
    return round(row.answers_mentioning / row.total_questions * 100, 2)


class VisibilityEvaluator:
    def __init__(self, gemini: SOVProvider) -> None:
        self.gemini = gemini

    def evaluate_questions(
        self,
        *,
        run_id: str,
        evaluated_at: str,
        on_response: Callable[[dict[str, Any]], None] | None = None,
    ) -> list[dict[str, Any]]:
        if not self.gemini.configured:
            raise RuntimeError("GEMINI_API_KEY is required for share-of-voice evaluation")

        records: list[dict[str, Any]] = []
        for question_index, (question_id, question) in enumerate(
            BUYER_QUESTION_RECORDS,
            start=1,
        ):
            prompt = (
                "Answer the following consumer hair-care question in a neutral, concise way. "
                "Do not force brand names, invent product details, or claim medical outcomes. "
                "Mention a brand only if it is genuinely part of your recommendation. "
                "This output measures model-generated recommendations, not verified market share.\n"
                f"Question: {question}"
            )
            try:
                response = self.gemini.generate_content_response(prompt)
                record = _answer_record(
                    response,
                    run_id=run_id,
                    question_id=question_id,
                    question_index=question_index,
                    question=question,
                    model=self.gemini.model,
                    evaluated_at=evaluated_at,
                )
            except Exception as error:
                record = _failed_answer_record(
                    error,
                    run_id=run_id,
                    question_id=question_id,
                    question_index=question_index,
                    question=question,
                    model=self.gemini.model,
                    evaluated_at=evaluated_at,
                )
            if on_response is not None:
                on_response(record)
            records.append(record)
        return records

    def aggregate(
        self,
        records: list[dict[str, Any]],
        *,
        run_id: str,
        evaluated_at: str,
    ) -> list[ShareOfVoiceRow]:
        if len(records) != len(BUYER_QUESTIONS) or any(
            record.get("answer_status") != "success" for record in records
        ):
            return []
        answers = [str(record["answer_text"]) for record in records]
        citations_by_answer = [
            set(record.get("official_cited_brands", [])) for record in records
        ]
        metadata_available = all(
            record.get("grounding_metadata_available") is True for record in records
        )
        return calculate_share_rows(
            answers,
            self.gemini.model,
            run_id=run_id,
            evaluated_at=evaluated_at,
            cited_brands_by_answer=citations_by_answer,
            citation_metadata_available=metadata_available,
        )

    def evaluate(self) -> tuple[list[ShareOfVoiceRow], list[dict[str, Any]]]:
        run_id = uuid.uuid4().hex
        evaluated_at = datetime.now(timezone.utc).isoformat()
        records = self.evaluate_questions(run_id=run_id, evaluated_at=evaluated_at)
        return self.aggregate(records, run_id=run_id, evaluated_at=evaluated_at), records
