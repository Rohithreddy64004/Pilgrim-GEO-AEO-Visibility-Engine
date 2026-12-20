import hashlib
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from backend.app.config import Settings, settings
from backend.app.models import SourceDiscussion
from backend.app.services.provider_models import SourceFetchResult


logger = logging.getLogger(__name__)

GROUNDSOCIAL_ENDPOINT = "https://api.groundsocial.dev/v1/prism/audience-questions"
HAIR_TOPICS = (
    "hair fall",
    "hair growth",
    "rosemary oil for hair",
    "hair care routines",
    "hair thinning",
)

_QUESTION_KEYS = ("question", "audience_question", "query")
_SOURCE_LIST_KEYS = ("sources", "examples", "references", "threads", "posts")
_URL_KEYS = ("source_url", "url", "permalink", "link", "canonical_url")
_ID_KEYS = ("source_id", "id", "post_id", "thread_id", "item_id")
_DATE_KEYS = (
    "published_at",
    "date_published",
    "posted_at",
    "created_at",
    "created_utc",
    "created",
    "date",
    "timestamp",
)
_TEXT_KEYS = ("text", "body", "content", "snippet", "context", "description")
_PLATFORM_KEYS = ("platform", "source_platform", "network")
_QUESTION_CONTAINERS = ("questions", "items", "results", "audience_questions")


class GroundsocialAPIError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        retry_after: str | None = None,
        response_body: str | None = None,
        response_headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.retry_after = retry_after
        self.response_body = response_body
        self.response_headers = response_headers or {}


class GroundsocialQuotaError(GroundsocialAPIError):
    pass


GroundsocialFetchResult = SourceFetchResult


@dataclass(frozen=True)
class GroundsocialRawResponse:
    topic: str
    endpoint: str
    requested_at: str
    received_at: str
    status_code: int
    body: str
    response_headers: dict[str, str]


def _first_value(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return value
    return None


def _valid_http_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()
    parsed = urlparse(candidate)
    return candidate if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    return ""


def _find_question_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        if all(isinstance(item, dict) for item in payload):
            records = [item for item in payload if _first_value(item, _QUESTION_KEYS)]
            if records:
                return records
        for item in payload:
            found = _find_question_records(item)
            if found:
                return found
        return []
    if not isinstance(payload, dict):
        return []

    for key in _QUESTION_CONTAINERS:
        value = payload.get(key)
        if isinstance(value, list):
            records = [item for item in value if isinstance(item, dict) and _first_value(item, _QUESTION_KEYS)]
            if records:
                return records

    if _first_value(payload, _QUESTION_KEYS):
        return [payload]

    for key in ("data", "result", "response"):
        if key in payload:
            found = _find_question_records(payload[key])
            if found:
                return found
    return []


def _contains_question_container(payload: Any) -> bool:
    if isinstance(payload, dict):
        if any(isinstance(payload.get(key), list) for key in _QUESTION_CONTAINERS):
            return True
        return any(
            _contains_question_container(payload.get(key))
            for key in ("data", "result", "response")
            if key in payload
        )
    if isinstance(payload, list):
        return any(_contains_question_container(item) for item in payload)
    return False


def _source_records(question_record: dict[str, Any]) -> list[dict[str, Any]]:
    for key in _SOURCE_LIST_KEYS:
        sources = question_record.get(key)
        if isinstance(sources, list):
            return [source for source in sources if isinstance(source, dict)] or [question_record]
    return [question_record]


def _platforms(question_record: dict[str, Any], source_record: dict[str, Any]) -> list[str]:
    value = _first_value(source_record, _PLATFORM_KEYS)
    if value is None:
        value = _first_value(question_record, _PLATFORM_KEYS)
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()] or ["unknown"]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return ["unknown"]


def normalize_audience_questions(
    payload: Any,
    *,
    topic: str,
    fetched_at: str | None = None,
) -> list[SourceDiscussion]:
    records = _find_question_records(payload)
    if not records:
        if _contains_question_container(payload):
            return []
        raise GroundsocialAPIError(
            "Groundsocial returned a successful response without a recognized audience-question list."
        )

    timestamp = fetched_at or datetime.now(timezone.utc).isoformat()
    normalized: dict[str, SourceDiscussion] = {}
    for record in records:
        question_value = _first_value(record, _QUESTION_KEYS)
        question = _as_text(question_value)
        if not question or not question.strip():
            continue

        for source in _source_records(record):
            source_url = _valid_http_url(_first_value(source, _URL_KEYS))
            if not source_url:
                source_url = _valid_http_url(_first_value(record, _URL_KEYS))
            source_id_value = _first_value(source, _ID_KEYS)
            if source_id_value is None:
                source_id_value = _first_value(record, _ID_KEYS)
            for platform in _platforms(record, source):
                stable_value = source_url
                if not stable_value and source_id_value is not None:
                    stable_value = f"{platform}\0{source_id_value}"
                if not stable_value:
                    stable_value = f"{platform}\0{question}\0{_as_text(_first_value(source, _DATE_KEYS))}"
                digest = hashlib.sha256(stable_value.encode("utf-8")).hexdigest()[:24]
                source_id = f"groundsocial-{digest}"

                published_at = _as_text(_first_value(source, _DATE_KEYS))
                if not published_at:
                    published_at = _as_text(_first_value(record, _DATE_KEYS))
                title = _as_text(_first_value(source, ("title", "name"))) or question
                text = _as_text(_first_value(source, _TEXT_KEYS))
                discussion = SourceDiscussion(
                    source_id=source_id,
                    provider_id=_as_text(source_id_value) if source_id_value is not None else None,
                    source_url=source_url,
                    title=title,
                    text=text,
                    original_question=question,
                    platform=platform,
                    published_at=published_at,
                    source_type="groundsocial",
                    provenance={
                        "provider": "groundsocial",
                        "endpoint": GROUNDSOCIAL_ENDPOINT,
                        "topic": topic,
                        "fetched_at": timestamp,
                    },
                )
                previous = normalized.get(source_id)
                if previous is None:
                    normalized[source_id] = discussion
                else:
                    previous_topics = previous.provenance.setdefault("topics", [topic])
                    if topic not in previous_topics:
                        previous_topics.append(topic)
                    platforms = previous.provenance.setdefault("platforms", [previous.platform])
                    if platform not in platforms:
                        platforms.append(platform)
    return list(normalized.values())


class GroundsocialClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        config: Settings = settings,
        session: requests.Session | None = None,
        endpoint: str = GROUNDSOCIAL_ENDPOINT,
    ) -> None:
        self.api_key = api_key if api_key is not None else config.groundsocial_api_key
        self.config = config
        self.session = session or requests.Session()
        self.endpoint = endpoint

    def fetch_topic_raw_once(self, topic: str) -> GroundsocialRawResponse:
        if not self.api_key:
            raise GroundsocialAPIError(
                "GROUNDSOCIAL_API_KEY is required to fetch audience questions."
            )

        requested_at = datetime.now(timezone.utc).isoformat()
        try:
            response = self.session.get(
                self.endpoint,
                params={"topic": topic},
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.config.request_timeout_seconds,
            )
        except requests.RequestException as error:
            raise GroundsocialAPIError(
                f"Groundsocial request failed in its single allowed attempt: {error}"
            ) from error

        received_at = datetime.now(timezone.utc).isoformat()
        safe_header_names = {
            "content-type",
            "date",
            "x-request-id",
            "x-ratelimit-limit",
            "x-ratelimit-remaining",
            "x-credits-remaining",
        }
        response_headers = {
            name.casefold(): value
            for name, value in response.headers.items()
            if name.casefold() in safe_header_names
        }
        response_body = response.text
        if response.status_code == 402:
            raise GroundsocialQuotaError(
                "Groundsocial quota or spend cap is exhausted.",
                status_code=402,
                error_code="quota_exhausted",
                response_body=response_body,
                response_headers=response_headers,
            )
        if not 200 <= response.status_code < 300:
            raise GroundsocialAPIError(
                f"Groundsocial request failed with HTTP {response.status_code}.",
                status_code=response.status_code,
                response_body=response_body,
                response_headers=response_headers,
            )

        return GroundsocialRawResponse(
            topic=topic,
            endpoint=self.endpoint,
            requested_at=requested_at,
            received_at=received_at,
            status_code=response.status_code,
            body=response.text,
            response_headers=response_headers,
        )

    def _retry_delay(self, error: GroundsocialAPIError, attempt: int) -> float:
        if error.retry_after:
            try:
                return min(max(float(error.retry_after), 0.0), 30.0)
            except ValueError:
                pass
        return float(min(2 ** (attempt - 1), 8))

    def _fetch_topic(self, topic: str) -> tuple[list[SourceDiscussion], int, dict[str, Any]]:
        if not self.api_key:
            raise GroundsocialAPIError(
                "GROUNDSOCIAL_API_KEY is required to fetch audience questions."
            )

        for attempt in range(1, self.config.retry_attempts + 1):
            try:
                response = self.session.get(
                    self.endpoint,
                    params={"topic": topic},
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=self.config.request_timeout_seconds,
                )
            except requests.RequestException as error:
                if attempt == self.config.retry_attempts:
                    raise GroundsocialAPIError(
                        f"Groundsocial request failed after {attempt} attempts: {error}"
                    ) from error
                logger.warning(
                    "groundsocial_request_retry",
                    extra={"attempt": attempt, "topic": topic},
                    exc_info=True,
                )
                time.sleep(min(2 ** (attempt - 1), 8))
                continue

            if response.status_code == 404:
                return [], 404, {"result": "no_questions"}

            if response.status_code == 402:
                raise GroundsocialQuotaError(
                    "Groundsocial quota or spend cap is exhausted.",
                    status_code=402,
                    error_code="quota_exhausted",
                )

            retryable = response.status_code == 429 or response.status_code == 503 or response.status_code >= 500
            if retryable:
                error = GroundsocialAPIError(
                    f"Groundsocial request failed with HTTP {response.status_code}.",
                    status_code=response.status_code,
                    retry_after=response.headers.get("Retry-After"),
                )
                if attempt == self.config.retry_attempts:
                    raise error
                logger.warning(
                    "groundsocial_api_retry",
                    extra={"attempt": attempt, "status_code": response.status_code, "topic": topic},
                )
                time.sleep(self._retry_delay(error, attempt))
                continue

            if response.status_code >= 400:
                try:
                    error_payload = response.json()
                except ValueError:
                    error_payload = {}
                details = error_payload.get("error", {}) if isinstance(error_payload, dict) else {}
                error_code = details.get("code") if isinstance(details, dict) else None
                hint = details.get("hint") if isinstance(details, dict) else None
                message = f"Groundsocial request failed with HTTP {response.status_code}."
                if hint:
                    message += f" {hint}"
                raise GroundsocialAPIError(
                    message,
                    status_code=response.status_code,
                    error_code=error_code,
                )

            try:
                payload = response.json()
            except ValueError as error:
                raise GroundsocialAPIError(
                    "Groundsocial returned a non-JSON success response.",
                    status_code=response.status_code,
                ) from error
            try:
                discussions = normalize_audience_questions(payload, topic=topic)
            except GroundsocialAPIError as error:
                raise GroundsocialAPIError(
                    str(error),
                    status_code=response.status_code,
                    error_code="invalid_response",
                ) from error
            metadata = {
                key: value
                for key, value in payload.items()
                if key in {"request_id", "credits_used", "credits_remaining"}
            } if isinstance(payload, dict) else {}
            return discussions, response.status_code, metadata

        raise RuntimeError("Groundsocial request retry loop ended unexpectedly")

    def fetch_topics(
        self,
        topics: tuple[str, ...] = HAIR_TOPICS,
    ) -> GroundsocialFetchResult:
        result = GroundsocialFetchResult()
        records: dict[str, SourceDiscussion] = {}
        quota_exhausted = False

        for topic in topics:
            fetched_at = datetime.now(timezone.utc).isoformat()
            try:
                discussions, status_code, metadata = self._fetch_topic(topic)
            except GroundsocialQuotaError as error:
                quota_exhausted = True
                result.warnings.append(
                    "Groundsocial quota or spend cap is exhausted; remaining topic queries were skipped."
                )
                result.events.append(
                    self._event(topic, fetched_at, error.status_code or 402, 0, error.error_code)
                )
                logger.warning(
                    "groundsocial_quota_exhausted",
                    extra={"topic": topic, "status_code": error.status_code},
                )
                break
            except GroundsocialAPIError as error:
                result.warnings.append(f"Groundsocial query for {topic!r} failed: {error}")
                result.events.append(
                    self._event(topic, fetched_at, error.status_code or 0, 0, error.error_code)
                )
                logger.error(
                    "groundsocial_topic_failed",
                    extra={
                        "topic": topic,
                        "status_code": error.status_code,
                        "error_code": error.error_code,
                    },
                )
                if error.status_code in {401, 403}:
                    result.warnings.append(
                        "Groundsocial authentication or account access failed; remaining topic queries were skipped."
                    )
                    break
                continue

            for discussion in discussions:
                existing = records.get(discussion.source_id)
                if existing:
                    topics_seen = existing.provenance.setdefault("topics", [existing.provenance["topic"]])
                    if topic not in topics_seen:
                        topics_seen.append(topic)
                else:
                    discussion.provenance["topics"] = [topic]
                    records[discussion.source_id] = discussion
            result.events.append(
                self._event(topic, fetched_at, status_code, len(discussions), None, metadata)
            )

        result.discussions = list(records.values())
        if quota_exhausted:
            logger.info("groundsocial_fetch_partial", extra={"result_count": len(records)})
        return result

    def fetch_topic(self, topic: str) -> list[SourceDiscussion]:
        discussions, _, _ = self._fetch_topic(topic)
        return discussions

    def _event(
        self,
        topic: str,
        fetched_at: str,
        status_code: int,
        result_count: int,
        error_code: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event_key = f"{fetched_at}|{topic}|{status_code}"
        return {
            "event_id": hashlib.sha256(event_key.encode("utf-8")).hexdigest(),
            "provider": "groundsocial",
            "endpoint": self.endpoint,
            "topic": topic,
            "fetched_at": fetched_at,
            "status_code": status_code,
            "result_count": result_count,
            "error_code": error_code,
            "metadata": metadata or {},
        }
