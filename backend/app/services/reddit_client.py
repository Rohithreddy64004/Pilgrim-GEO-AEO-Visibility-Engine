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

REDDIT_TOKEN_ENDPOINT = "https://www.reddit.com/api/v1/access_token"
REDDIT_SEARCH_ENDPOINT = "https://oauth.reddit.com/search"
REDDIT_TOPICS = (
    "hair fall",
    "hair loss",
    "hair growth",
    "hair shedding",
    "hair thinning",
    "hair washing",
    "shampoo",
    "scalp care",
    "dandruff",
    "hair breakage",
    "hair oil",
)


def _iso_date(value: Any) -> str:
    if not isinstance(value, (int, float)) or value < 0:
        return ""
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


def _valid_http_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()
    parsed = urlparse(candidate)
    return candidate if parsed.scheme in {"http", "https"} and parsed.netloc else ""


class RedditClient:
    """Official Reddit OAuth API client for permitted public search access."""

    def __init__(
        self,
        *,
        config: Settings = settings,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.session = session or requests.Session()
        self.sleep = sleep
        self.endpoint = REDDIT_SEARCH_ENDPOINT

    @property
    def configured(self) -> bool:
        return self.config.reddit_configured

    def _retry_delay(self, attempt_index: int) -> float:
        base = min(2**attempt_index, 8)
        jitter = random.uniform(0.0, self.config.retry_jitter_seconds)
        return round(base + jitter, 3)

    def _request_with_retries(
        self,
        operation: Callable[[], requests.Response],
        operation_name: str,
    ) -> requests.Response:
        for attempt in range(self.config.retry_attempts):
            try:
                response = operation()
            except requests.RequestException:
                if attempt + 1 >= self.config.retry_attempts:
                    raise
                self.sleep(self._retry_delay(attempt))
                continue
            retryable = (
                response.status_code == 429
                or response.status_code >= 500
            )
            if retryable and attempt + 1 < self.config.retry_attempts:
                self.sleep(self._retry_delay(attempt))
                continue
            return response
        raise RuntimeError(f"Reddit {operation_name} retry loop ended unexpectedly")

    def _access_token(self) -> str:
        if not self.config.reddit_configured:
            raise RuntimeError("Official Reddit OAuth credentials are unavailable.")
        response = self._request_with_retries(
            lambda: self.session.post(
                REDDIT_TOKEN_ENDPOINT,
                auth=(self.config.reddit_client_id, self.config.reddit_client_secret),
                headers={"User-Agent": self.config.reddit_user_agent},
                data={
                    "grant_type": "password",
                    "username": self.config.reddit_username,
                    "password": self.config.reddit_password,
                },
                timeout=self.config.request_timeout_seconds,
            ),
            "OAuth",
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Reddit OAuth failed with HTTP {response.status_code}."
            )
        payload = response.json()
        token = payload.get("access_token") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token:
            raise RuntimeError("Reddit OAuth returned no access token.")
        return token

    def fetch_topics(
        self,
        topics: tuple[str, ...] = REDDIT_TOPICS,
    ) -> SourceFetchResult:
        result = SourceFetchResult()
        if not self.configured:
            result.warnings.append(
                "Official Reddit OAuth credentials are unavailable; no Reddit request was made."
            )
            return result

        token = self._access_token()
        sources: dict[str, SourceDiscussion] = {}
        for topic in topics:
            after: str | None = None
            for page in range(1, self.config.stackexchange_max_pages + 1):
                requested_at = datetime.now(timezone.utc).isoformat()
                params: dict[str, str | int] = {
                    "q": topic,
                    "sort": "new",
                    "t": "all",
                    "limit": 100,
                    "type": "link",
                    "restrict_sr": "false",
                }
                if after:
                    params["after"] = after
                response = self._request_with_retries(
                    lambda: self.session.get(
                        REDDIT_SEARCH_ENDPOINT,
                        params=params,
                        headers={
                            "Authorization": f"bearer {token}",
                            "User-Agent": self.config.reddit_user_agent,
                        },
                        timeout=self.config.request_timeout_seconds,
                    ),
                    "search",
                )
                if response.status_code != 200:
                    result.warnings.append(
                        f"Reddit query for {topic!r} returned HTTP {response.status_code}."
                    )
                    result.events.append(
                        self._event(
                            topic,
                            page,
                            requested_at,
                            response.status_code,
                            0,
                            f"http_{response.status_code}",
                        )
                    )
                    break
                payload = response.json()
                listing = payload.get("data", {}) if isinstance(payload, dict) else {}
                children = listing.get("children", []) if isinstance(listing, dict) else []
                normalized_count = 0
                for child in children:
                    if not isinstance(child, dict):
                        continue
                    data = child.get("data")
                    if not isinstance(data, dict):
                        continue
                    discussion = self._normalize_item(data, topic, requested_at)
                    if discussion is not None:
                        sources[discussion.source_id] = discussion
                        normalized_count += 1
                after = listing.get("after") if isinstance(listing, dict) else None
                result.events.append(
                    self._event(
                        topic,
                        page,
                        requested_at,
                        200,
                        normalized_count,
                        None,
                        {"after": after},
                    )
                )
                if not isinstance(after, str) or not after:
                    break

        result.discussions = list(sources.values())
        return result

    def _normalize_item(
        self,
        item: dict[str, Any],
        topic: str,
        fetched_at: str,
    ) -> SourceDiscussion | None:
        post_id = item.get("id")
        title = item.get("title")
        permalink = item.get("permalink")
        subreddit = item.get("subreddit")
        if (
            not isinstance(post_id, str)
            or not post_id
            or not isinstance(title, str)
            or not title.strip()
            or not isinstance(permalink, str)
            or not permalink
            or not isinstance(subreddit, str)
            or not subreddit
        ):
            return None
        source_url = _valid_http_url(f"https://www.reddit.com{permalink}")
        if not source_url:
            return None
        source_id = f"reddit-{subreddit.casefold()}-{post_id}"
        return SourceDiscussion(
            source_id=source_id,
            provider_id=post_id,
            source_url=source_url,
            title=title.strip(),
            text=item.get("selftext", "") if isinstance(item.get("selftext"), str) else "",
            original_question=title.strip(),
            platform="reddit",
            published_at=_iso_date(item.get("created_utc")),
            source_type="reddit",
            provenance={
                "provider": "reddit",
                "endpoint": REDDIT_SEARCH_ENDPOINT,
                "topic": topic,
                "subreddit": subreddit,
                "fetched_at": fetched_at,
                "request_parameters": {"q": topic, "sort": "new", "t": "all"},
            },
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
        event_key = f"{requested_at}|reddit|{topic}|{page}"
        return {
            "event_id": hashlib.sha256(event_key.encode("utf-8")).hexdigest(),
            "provider": "reddit",
            "endpoint": REDDIT_SEARCH_ENDPOINT,
            "topic": topic,
            "fetched_at": requested_at,
            "status_code": status_code,
            "result_count": result_count,
            "error_code": error_code,
            "metadata": metadata or {},
        }
