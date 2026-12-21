from html import unescape
import hashlib
import logging
import random
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from backend.app.config import Settings, settings
from backend.app.models import SourceDiscussion
from backend.app.services.provider_models import SourceFetchResult


logger = logging.getLogger(__name__)

STACKEXCHANGE_ENDPOINT = "https://api.stackexchange.com/2.3/search"
STACKEXCHANGE_TOPICS = (
    "hair fall",
    "hair loss",
    "hair shedding",
    "hair growth",
    "hair growth cycle",
    "rosemary oil",
    "hair care",
    "hair thinning",
    "hair washing",
    "shampoo",
    "scalp care",
    "dandruff",
    "hair breakage",
    "hair oil",
    "hair care routine",
    "hair care products",
    "hair follicle",
    "hair density",
    "hair texture",
    "hair styling",
    "hair dye",
    "hair conditioner",
    "hair mask",
    "hair serum",
    "hair products",
    "hair regrowth",
    "hair root",
    "hair color",
    "scalp itching",
    "scalp dryness",
    "scalp psoriasis",
)
STACKEXCHANGE_API_TERMS = "https://stackoverflow.com/legal/api-terms-of-use"
_LICENSE_URLS = {
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
    "CC BY-SA 3.0": "https://creativecommons.org/licenses/by-sa/3.0/",
}


def _http_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    parsed = urlparse(value.strip())
    return value.strip() if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def _iso_date(value: Any) -> str:
    if not isinstance(value, int) or value < 0:
        return ""
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


def _license_url(value: Any) -> str:
    return _LICENSE_URLS.get(value, "") if isinstance(value, str) else ""


class StackExchangeClient:
    """Reads public Stack Exchange questions through the official API."""

    def __init__(
        self,
        *,
        config: Settings = settings,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        endpoint: str = STACKEXCHANGE_ENDPOINT,
        site: str | None = None,
        page_size: int = 50,
    ) -> None:
        if not 1 <= page_size <= 50:
            raise ValueError("Stack Exchange page_size must be between 1 and 50.")
        self.config = config
        self.session = session or requests.Session()
        self.sleep = sleep
        self.endpoint = endpoint
        self.site = site or config.stackexchange_site
        self.page_size = page_size

    def _retry_delay(self, attempt_index: int) -> float:
        base = min(2**attempt_index, 8)
        jitter = random.uniform(0.0, self.config.retry_jitter_seconds)
        return round(base + jitter, 3)

    def fetch_topics(
        self,
        topics: tuple[str, ...] = STACKEXCHANGE_TOPICS,
        *,
        fromdate: int | None = None,
    ) -> SourceFetchResult:
        result = SourceFetchResult()
        sources: dict[str, SourceDiscussion] = {}
        backoff_seconds = 0.0
        stop_requests = False

        for topic in topics:
            if stop_requests:
                break
            for page in range(1, self.config.stackexchange_max_pages + 1):
                if backoff_seconds > 0:
                    self.sleep(backoff_seconds)
                    backoff_seconds = 0.0

                requested_at = datetime.now(timezone.utc).isoformat()
                params: dict[str, str | int] = {
                    "site": self.site,
                    "intitle": topic,
                    "order": "desc",
                    "sort": "creation",
                    "pagesize": self.page_size,
                    "page": page,
                }
                if fromdate is not None:
                    params["fromdate"] = fromdate

                response = None
                request_error: requests.RequestException | None = None
                attempts_used = 0
                for attempt in range(self.config.retry_attempts):
                    attempts_used = attempt + 1
                    try:
                        response = self.session.get(
                            self.endpoint,
                            params=params,
                            headers={"Accept": "application/json"},
                            timeout=self.config.request_timeout_seconds,
                        )
                    except requests.RequestException as error:
                        request_error = error
                        if attempt + 1 < self.config.retry_attempts:
                            self.sleep(self._retry_delay(attempt))
                            continue
                        break
                    if response.status_code >= 500 and attempt + 1 < self.config.retry_attempts:
                        self.sleep(self._retry_delay(attempt))
                        continue
                    break

                if response is None:
                    result.warnings.append(
                        f"Stack Exchange query for {topic!r} failed due to a request error."
                    )
                    result.events.append(
                        self._event(
                            topic,
                            page,
                            requested_at,
                            0,
                            0,
                            "request_error",
                            {"attempts": attempts_used},
                        )
                    )
                    logger.warning(
                        "stackexchange_request_failed",
                        extra={
                            "topic": topic,
                            "page": page,
                            "error_type": type(request_error).__name__
                            if request_error
                            else "unknown",
                        },
                    )
                    break

                if response.status_code != 200:
                    try:
                        error_payload = response.json()
                    except (TypeError, ValueError):
                        error_payload = {}
                    error_id = (
                        error_payload.get("error_id")
                        if isinstance(error_payload, dict)
                        else None
                    )
                    error_name = (
                        error_payload.get("error_name")
                        if isinstance(error_payload, dict)
                        else None
                    )
                    error_code = (
                        str(error_name)
                        if isinstance(error_name, str) and error_name
                        else f"http_{response.status_code}"
                    )
                    result.warnings.append(
                        f"Stack Exchange query for {topic!r} returned HTTP {response.status_code}."
                    )
                    result.events.append(
                        self._event(
                            topic,
                            page,
                            requested_at,
                            response.status_code,
                            0,
                            error_code,
                            {"attempts": attempts_used},
                        )
                    )
                    error_text = str(error_name or "").casefold()
                    if (
                        response.status_code in {402, 401, 403, 429}
                        or error_id == 502
                        or "throttl" in error_text
                        or "quota" in error_text
                    ):
                        stop_requests = True
                    break

                try:
                    payload = response.json()
                except (TypeError, ValueError):
                    result.warnings.append(
                        f"Stack Exchange query for {topic!r} returned invalid JSON."
                    )
                    result.events.append(
                        self._event(topic, page, requested_at, 200, 0, "invalid_json")
                    )
                    break

                if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                    result.warnings.append(
                        f"Stack Exchange query for {topic!r} returned an invalid response shape."
                    )
                    result.events.append(
                        self._event(topic, page, requested_at, 200, 0, "invalid_response")
                    )
                    break

                items = payload["items"]
                received_at = datetime.now(timezone.utc).isoformat()
                request_parameters: dict[str, Any] = dict(params)
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    source = self._normalize_item(
                        item,
                        topic,
                        received_at,
                        request_parameters=request_parameters,
                    )
                    if source is not None:
                        sources[source.source_id] = source

                remaining = payload.get("quota_remaining")
                backoff = payload.get("backoff")
                metadata: dict[str, Any] = {}
                metadata["request_started_at"] = requested_at
                metadata["response_received_at"] = received_at
                metadata["site"] = self.site
                metadata["request_parameters"] = request_parameters
                if isinstance(remaining, int):
                    metadata["quota_remaining"] = remaining
                    if remaining <= 0:
                        result.warnings.append(
                            "Stack Exchange quota is exhausted; remaining topic requests were skipped."
                        )
                        stop_requests = True
                if isinstance(backoff, (int, float)) and backoff > 0:
                    backoff_seconds = float(backoff)
                    metadata["backoff_seconds"] = backoff_seconds
                has_more = payload.get("has_more") is True
                metadata["has_more"] = has_more
                result.events.append(
                    self._event(
                        topic,
                        page,
                        requested_at,
                        200,
                        len(items),
                        None,
                        metadata,
                    )
                )

                if not has_more:
                    break
                if page == self.config.stackexchange_max_pages:
                    result.warnings.append(
                        f"Stack Exchange query for {topic!r} has more pages than the configured "
                        f"limit of {self.config.stackexchange_max_pages}."
                    )

        result.discussions = list(sources.values())
        return result

    def fetch_topics_for_sites(
        self,
        topics: tuple[str, ...] = STACKEXCHANGE_TOPICS,
        *,
        fromdate: int | None = None,
        sites: tuple[str, ...] | None = None,
    ) -> SourceFetchResult:
        """Fetch the same bounded topic set across configured official sites."""
        result = SourceFetchResult()
        discussions: dict[str, SourceDiscussion] = {}
        for site in sites or (self.site,):
            client = StackExchangeClient(
                config=self.config,
                session=self.session,
                sleep=self.sleep,
                endpoint=self.endpoint,
                site=site,
                page_size=self.page_size,
            )
            site_result = client.fetch_topics(topics, fromdate=fromdate)
            for discussion in site_result.discussions:
                discussions[discussion.source_id] = discussion
            result.events.extend(site_result.events)
            result.warnings.extend(site_result.warnings)
        result.discussions = list(discussions.values())
        return result

    def _normalize_item(
        self,
        item: dict[str, Any],
        topic: str,
        fetched_at: str,
        *,
        request_parameters: dict[str, Any] | None = None,
    ) -> SourceDiscussion | None:
        question_id = item.get("question_id")
        title = item.get("title")
        source_url = _http_url(item.get("link"))
        if not isinstance(question_id, int) or not isinstance(title, str) or not title.strip() or not source_url:
            return None

        owner = item.get("owner") if isinstance(item.get("owner"), dict) else {}
        author_name = owner.get("display_name")
        author_url = _http_url(owner.get("link"))
        license_name = item.get("content_license")
        host = urlparse(source_url).hostname or ""
        canonical_site = self.site
        if host.endswith(".stackexchange.com"):
            canonical_site = host[: -len(".stackexchange.com")]
        source_id = f"stackexchange-{canonical_site}-{question_id}"
        provenance: dict[str, Any] = {
            "provider": "stackexchange",
            "endpoint": self.endpoint,
            "site": canonical_site,
            "topic": topic,
            "fetched_at": fetched_at,
            "request_parameters": request_parameters or {"site": self.site, "intitle": topic},
            "api_terms_url": STACKEXCHANGE_API_TERMS,
        }
        if canonical_site != self.site:
            provenance["requested_site"] = self.site
        if isinstance(author_name, str) and author_name:
            provenance["author_name"] = author_name
        if author_url:
            provenance["author_url"] = author_url
        if isinstance(license_name, str) and license_name:
            provenance["license_name"] = license_name
            license_url = _license_url(license_name)
            if license_url:
                provenance["license_url"] = license_url

        return SourceDiscussion(
            source_id=source_id,
            provider_id=str(question_id),
            source_url=source_url,
            title=unescape(title).strip(),
            text=item.get("body", "") if isinstance(item.get("body"), str) else "",
            original_question=unescape(title).strip(),
            platform=f"Stack Exchange ({canonical_site})",
            published_at=_iso_date(item.get("creation_date")),
            source_type="stackexchange",
            provenance=provenance,
        )

    def _event(
        self,
        topic: str,
        page: int,
        requested_at: str,
        status_code: int,
        result_count: int,
        error_code: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event_key = f"{requested_at}|{self.site}|{topic}|{page}"
        return {
            "event_id": hashlib.sha256(event_key.encode("utf-8")).hexdigest(),
            "provider": "stackexchange",
            "endpoint": self.endpoint,
            "site": self.site,
            "topic": topic,
            "fetched_at": requested_at,
            "status_code": status_code,
            "result_count": result_count,
            "error_code": error_code,
            "metadata": metadata or {},
        }
