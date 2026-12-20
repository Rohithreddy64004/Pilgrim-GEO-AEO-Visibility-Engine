import logging
import secrets
import time
from collections import deque
from threading import Lock
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.responses import JSONResponse

from backend.app.config import settings


logger = logging.getLogger(__name__)
_basic_auth = HTTPBasic(auto_error=False)


def require_api_auth(
    request: Request,
    credentials: Annotated[HTTPBasicCredentials | None, Depends(_basic_auth)],
) -> str:
    username_setting = settings.api_auth_username
    password_setting = settings.api_auth_password
    if (
        username_setting is None
        or password_setting is None
        or not username_setting.get_secret_value()
        or not password_setting.get_secret_value()
    ):
        raise HTTPException(
            status_code=503,
            detail="API authentication is not configured; access is disabled.",
        )
    expected_username = username_setting.get_secret_value()
    expected_password = password_setting.get_secret_value()
    if credentials is None:
        authenticated = False
    else:
        username_matches = secrets.compare_digest(
            credentials.username,
            expected_username,
        )
        password_matches = secrets.compare_digest(
            credentials.password,
            expected_password,
        )
        authenticated = username_matches & password_matches
    if not authenticated:
        client_ip = request.client.host if request.client else "unknown"
        logger.warning(
            "api_authentication_failed",
            extra={
                "path": request.url.path,
                "client_ip": client_ip,
            },
        )
        allowed, retry_after = rate_limiter.allow(
            ("auth-fail", client_ip),
            limit=10,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many authentication failures.",
                headers={"Retry-After": str(retry_after)},
            )
        raise HTTPException(status_code=401, detail="Authentication required.")
    return credentials.username


class RequestRateLimiter:
    """Process-local sliding-window limits; production gateways should also limit traffic."""

    def __init__(self) -> None:
        self._requests: dict[tuple[str, str], deque[float]] = {}
        self._lock = Lock()

    def allow(
        self,
        key: tuple[str, str],
        *,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        current = time.monotonic() if now is None else now
        cutoff = current - window_seconds
        with self._lock:
            requests = self._requests.setdefault(key, deque())
            while requests and requests[0] <= cutoff:
                requests.popleft()
            if len(requests) >= limit:
                retry_after = max(1, int(requests[0] + window_seconds - current) + 1)
                return False, retry_after
            requests.append(current)
            if len(self._requests) > 10_000:
                expired = [
                    stored_key
                    for stored_key, stored_requests in self._requests.items()
                    if not stored_requests or stored_requests[-1] <= cutoff
                ]
                for stored_key in expired:
                    self._requests.pop(stored_key, None)
            return True, 0


rate_limiter = RequestRateLimiter()


async def rate_limit_requests(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path
    client_ip = request.client.host if request.client else "unknown"
    if request.method == "POST" and path in {
        "/ingestion",
        "/pipeline/run",
        "/share-of-voice/run",
    }:
        content_length = request.headers.get("content-length", "0")
        try:
            has_body = int(content_length) > 0
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid request content length."},
            )
        if has_body or request.headers.get("transfer-encoding"):
            return JSONResponse(
                status_code=422,
                content={"detail": "This operation does not accept a request body."},
            )

    if request.method == "POST" and path in {
        "/ingestion",
        "/pipeline/run",
        "/share-of-voice/run",
    }:
        key, limit, window = (f"metered:{path}", client_ip), 3, 60
    else:
        key, limit, window = ("api", client_ip), 120, 60

    allowed, retry_after = rate_limiter.allow(
        key,
        limit=limit,
        window_seconds=window,
    )
    if not allowed:
        logger.warning(
            "api_rate_limit_exceeded",
            extra={"path": path, "client_ip": client_ip},
        )
        return JSONResponse(
            status_code=429,
            content={"detail": "Request rate limit exceeded."},
            headers={"Retry-After": str(retry_after)},
        )
    return await call_next(request)
