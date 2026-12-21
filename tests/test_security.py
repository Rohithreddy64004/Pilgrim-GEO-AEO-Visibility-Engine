import base64
from unittest.mock import MagicMock, Mock

import pytest
from fastapi.testclient import TestClient
from fastapi.middleware.cors import CORSMiddleware
from pydantic import SecretStr, ValidationError

from backend.app.api import routes
from backend.app.config import Settings, settings
from backend.app import database as database_module
from backend.app.database import DataStore
from backend.app.main import app
from backend.app import security
from backend.app.security import RequestRateLimiter


_AUTH_HEADERS = {
    "Authorization": "Basic "
    + base64.b64encode(b"test-operator:test-password-for-api").decode("ascii")
}
_FIREBASE_ORIGIN = "https://pilgrim-geo-intelligence.web.app"


def _client_with_cors(origins: str) -> TestClient:
    config = Settings(_env_file=None, cors_origins=origins)
    cors_app = CORSMiddleware(
        app,
        allow_origins=config.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
    )
    return TestClient(cors_app)


def test_api_requires_operator_credentials(monkeypatch):
    with TestClient(app) as client:
        public_dashboard = client.get("/dashboard")
        protected_write = client.post("/pipeline/run")
        authenticated = client.get("/auth/check", headers=_AUTH_HEADERS)

    assert public_dashboard.status_code == 200
    assert protected_write.status_code == 401
    assert protected_write.json() == {"detail": "Authentication required."}
    assert authenticated.status_code == 200
    assert authenticated.json() == {"authenticated": True}

    monkeypatch.setattr(settings, "api_auth_username", None)
    monkeypatch.setattr(settings, "api_auth_password", None)
    with TestClient(app) as client:
        public_health = client.get("/health")
    assert public_health.status_code == 200
    assert public_health.json()["status"] == "ok"


def test_public_read_only_routes_work_without_credentials():
    paths = [
        "/health",
        "/dashboard",
        "/questions",
        "/share-of-voice",
        "/content",
        "/exports/questions.csv",
        "/exports/share-of-voice.csv",
        "/exports/share-of-voice-evidence.csv",
    ]
    with TestClient(app) as client:
        responses = [client.get(path) for path in paths]

    assert all(response.status_code == 200 for response in responses)


def test_protected_write_routes_still_require_credentials(monkeypatch):
    monkeypatch.setattr(security, "rate_limiter", RequestRateLimiter())
    paths = [
        "/ingestion",
        "/share-of-voice/run",
        "/pipeline/run",
    ]
    with TestClient(app) as client:
        responses = [client.post(path) for path in paths]

    assert all(response.status_code == 401 for response in responses)
    assert all(response.json() == {"detail": "Authentication required."} for response in responses)


def test_sign_in_allows_repeated_success_and_only_throttles_failed_auth(monkeypatch):
    limiter = RequestRateLimiter()
    monkeypatch.setattr(security, "rate_limiter", limiter)

    with TestClient(app) as client:
        successful = [
            client.get("/auth/check", headers=_AUTH_HEADERS)
            for _ in range(8)
        ]
        failed = [client.get("/auth/check") for _ in range(10)]
        throttled = client.get("/auth/check")
        successful_after_failures = client.get("/auth/check", headers=_AUTH_HEADERS)

    assert all(response.status_code == 200 for response in successful)
    assert all(response.status_code == 401 for response in failed)
    assert throttled.status_code == 429
    assert throttled.json()["detail"] == "Too many authentication failures."
    assert successful_after_failures.status_code == 200
    assert len(limiter._requests[("auth-fail", "testclient")]) == 10


def test_database_readiness_is_fail_closed_and_does_not_expose_connection_error(monkeypatch):
    class UnavailableStore:
        def ping(self):
            raise RuntimeError("mongodb://private-user:private-password@host")

    monkeypatch.setattr(routes, "get_store", lambda: UnavailableStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Persistence service is unavailable."}
    assert "private-password" not in response.text


def test_unexpected_api_errors_return_generic_response(monkeypatch):
    def fail():
        raise RuntimeError("private-provider-token")

    monkeypatch.setattr(routes, "get_store", fail)
    with TestClient(
        app,
        headers=_AUTH_HEADERS,
        raise_server_exceptions=False,
    ) as client:
        response = client.get("/dashboard")

    assert response.status_code == 500
    assert response.json() == {"detail": "The request could not be completed."}
    assert "private-provider-token" not in response.text


def test_metered_action_rejects_unexpected_body():
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.post("/pipeline/run", json={"unexpected": "value"})
    assert response.status_code == 422
    assert "does not accept a request body" in response.json()["detail"]


def test_local_json_store_readiness_checks_store_file(tmp_path):
    config = Settings(_env_file=None, data_dir=tmp_path / "data")
    store = DataStore(config)
    store.ping()
    (config.data_dir / "local_store.json").parent.mkdir(parents=True, exist_ok=True)
    (config.data_dir / "local_store.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        store.ping()


def test_mongodb_ping_and_indexes_are_mocked_and_bounded(monkeypatch):
    collection = Mock()
    collection.replace_one.return_value.upserted_id = "inserted-id"
    database = MagicMock()
    database.__getitem__.return_value = collection
    client = MagicMock()
    client.__getitem__.return_value = database
    mongo_client_factory = Mock(return_value=client)
    monkeypatch.setattr(database_module, "MongoClient", mongo_client_factory)
    config = Settings(
        _env_file=None,
        mongodb_uri="mongodb+srv://cluster.example.net/pilgrim",
        request_timeout_seconds=3,
    )
    store = DataStore(config)

    store.ping()
    store.upsert(
        "sources",
        "source_id",
        {"source_id": "test-source", "source_type": "stackexchange"},
    )
    store.upsert(
        "sources",
        "source_id",
        {"source_id": "test-source-2", "source_type": "stackexchange"},
    )

    client.admin.command.assert_called_once_with("ping")
    collection.create_index.assert_any_call("source_id", unique=True)
    collection.create_index.assert_any_call(
        [("source_type", 1), ("published_at", -1)]
    )
    assert collection.create_index.call_count == 2
    mongo_client_factory.assert_called_once_with(
        config.mongodb_uri,
        serverSelectionTimeoutMS=3_000,
    )


def test_production_settings_require_strong_auth_tls_and_mongodb():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_environment="production",
            api_auth_username=SecretStr("operator"),
            api_auth_password=SecretStr("too-short"),
            mongodb_uri="mongodb://localhost/pilgrim",
            cors_origins="https://dashboard.example.com",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_environment="production",
            api_auth_username=SecretStr("operator"),
            api_auth_password=SecretStr("a-long-production-password"),
            mongodb_uri="mongodb://localhost/pilgrim",
            cors_origins="http://dashboard.example.com",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_environment="production",
            api_auth_username=SecretStr("operator"),
            api_auth_password=SecretStr("a-long-production-password"),
            mongodb_uri="mongodb://localhost/pilgrim",
            cors_origins="*",
        )

    production = Settings(
        _env_file=None,
        app_environment="production",
        api_auth_username=SecretStr("operator"),
        api_auth_password=SecretStr("a-long-production-password"),
        mongodb_uri="mongodb+srv://cluster.example.net/pilgrim",
        cors_origins="https://dashboard.example.com",
    )
    assert production.cors_origin_list == ["https://dashboard.example.com"]
    assert "a-long-production-password" not in repr(production)


def test_sliding_window_rate_limit_returns_retry_after():
    limiter = RequestRateLimiter()
    key = ("api", "127.0.0.1")

    assert limiter.allow(key, limit=2, window_seconds=60, now=100) == (True, 0)
    assert limiter.allow(key, limit=2, window_seconds=60, now=110) == (True, 0)
    allowed, retry_after = limiter.allow(
        key,
        limit=2,
        window_seconds=60,
        now=120,
    )
    assert allowed is False
    assert retry_after == 41
    assert limiter.allow(key, limit=2, window_seconds=60, now=161) == (True, 0)


def test_disallowed_cors_origin_is_not_reflected():
    with TestClient(app) as client:
        response = client.options(
            "/health",
            headers={
                "Origin": "https://attacker.example",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_firebase_origin_get_and_preflight_preserve_api_access_controls(monkeypatch):
    monkeypatch.setattr(security, "rate_limiter", RequestRateLimiter())
    with _client_with_cors(
        " http://localhost:5173/ , " + _FIREBASE_ORIGIN + "/ "
    ) as client:
        preflight = client.options(
            "/pipeline/run",
            headers={
                "Origin": _FIREBASE_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        health = client.get("/health", headers={"Origin": _FIREBASE_ORIGIN})
        protected_write = client.post(
            "/pipeline/run",
            headers={"Origin": _FIREBASE_ORIGIN},
        )

    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == _FIREBASE_ORIGIN
    assert "POST" in preflight.headers["access-control-allow-methods"]
    allowed_headers = preflight.headers["access-control-allow-headers"].casefold()
    assert "authorization" in allowed_headers
    assert "content-type" in allowed_headers
    assert health.status_code == 200
    assert health.headers["access-control-allow-origin"] == _FIREBASE_ORIGIN
    assert health.json()["status"] == "ok"
    assert protected_write.status_code == 401
    assert protected_write.headers["access-control-allow-origin"] == _FIREBASE_ORIGIN
    assert protected_write.json() == {"detail": "Authentication required."}


def test_unapproved_origin_cannot_read_or_preflight():
    with _client_with_cors(_FIREBASE_ORIGIN) as client:
        read = client.get(
            "/health",
            headers={"Origin": "https://attacker.example"},
        )
        preflight = client.options(
            "/pipeline/run",
            headers={
                "Origin": "https://attacker.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    assert read.status_code == 200
    assert "access-control-allow-origin" not in read.headers
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers


def test_production_frontend_origin_normalizes_comma_separated_configuration():
    config = Settings(
        _env_file=None,
        cors_origins=(
            " https://pilgrim-geo-intelligence.web.app/ , "
            "https://admin.example.com/ "
        ),
    )

    assert config.cors_origin_list == [
        _FIREBASE_ORIGIN,
        "https://admin.example.com",
    ]
