from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    groundsocial_api_key: str | None = None
    app_environment: Literal["development", "production"] = "development"
    api_auth_username: SecretStr | None = None
    api_auth_password: SecretStr | None = None
    source_provider: Literal["groundsocial", "stackexchange", "reddit"] = "stackexchange"
    stackexchange_site: str = "medicalsciences"
    stackexchange_sites: str = "biology,chemistry,skeptics"
    stackexchange_max_pages: int = Field(default=1, ge=1, le=5)
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_username: str | None = None
    reddit_password: str | None = None
    reddit_user_agent: str = "PilgrimGEO/1.0"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    mongodb_uri: str | None = None
    mongodb_database: str = "pilgrim_geo_engine"
    data_dir: Path = PROJECT_ROOT / "data"
    output_dir: Path = PROJECT_ROOT / "output"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    demo_mode: bool = False
    allow_metered_operations: bool = False
    allow_sov_evaluation: bool = False
    scheduler_enabled: bool = False
    scheduler_owner: Literal["apscheduler", "render_cron"] = "apscheduler"
    pipeline_schedule_day_of_week: str = Field(
        default="mon",
        pattern=r"^(mon|tue|wed|thu|fri|sat|sun)$",
    )
    pipeline_schedule_hour_utc: int = Field(default=9, ge=0, le=23)
    retry_attempts: int = Field(default=3, ge=1, le=8)
    retry_jitter_seconds: float = Field(default=0.25, ge=0, le=5)
    request_timeout_seconds: int = Field(default=20, ge=1, le=120)

    @model_validator(mode="after")
    def validate_security_configuration(self) -> "Settings":
        origins = self.cors_origin_list
        if not origins:
            raise ValueError("At least one explicit CORS origin must be configured.")
        for origin in origins:
            parsed = urlsplit(origin)
            try:
                port = parsed.port
            except ValueError as error:
                raise ValueError("CORS_ORIGINS contains an invalid port.") from error
            if port == 0:
                raise ValueError("CORS_ORIGINS contains an invalid port.")
            if (
                origin == "*"
                or "*" in parsed.netloc
                or parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("CORS_ORIGINS must contain explicit origins without paths.")
            if parsed.scheme != "https" and not (
                self.app_environment == "development"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            ):
                raise ValueError("Non-local CORS origins must use HTTPS.")

        if self.app_environment == "production":
            username = self.api_auth_username.get_secret_value() if self.api_auth_username else ""
            password = self.api_auth_password.get_secret_value() if self.api_auth_password else ""
            if len(username) < 3 or len(password) < 16:
                raise ValueError(
                    "Production requires an API username and a password of at least 16 characters."
                )
            if not self.mongodb_uri:
                raise ValueError("Production requires MongoDB persistence.")
            mongo_uri = urlsplit(self.mongodb_uri)
            mongo_query = parse_qs(mongo_uri.query)
            tls_values = [
                value.casefold()
                for key, values in mongo_query.items()
                if key.casefold() in {"tls", "ssl"}
                for value in values
            ]
            tls_values_are_enabled = bool(tls_values) and all(
                value in {"true", "1", "yes"} for value in tls_values
            )
            if mongo_uri.scheme == "mongodb+srv":
                tls_enabled = not tls_values or all(
                    value in {"true", "1", "yes"} for value in tls_values
                )
            else:
                tls_enabled = tls_values_are_enabled
            if (
                mongo_uri.scheme not in {"mongodb", "mongodb+srv"}
                or not mongo_uri.hostname
                or not tls_enabled
            ):
                raise ValueError("Production MongoDB connections must use TLS.")
        return self

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def api_auth_configured(self) -> bool:
        return bool(
            self.api_auth_username
            and self.api_auth_username.get_secret_value()
            and self.api_auth_password
            and self.api_auth_password.get_secret_value()
        )

    @property
    def groundsocial_configured(self) -> bool:
        return bool(self.groundsocial_api_key)

    @property
    def source_provider_configured(self) -> bool:
        if self.source_provider == "stackexchange":
            return True
        if self.source_provider == "reddit":
            return self.reddit_configured
        return False

    @property
    def reddit_configured(self) -> bool:
        return bool(
            self.reddit_client_id
            and self.reddit_client_secret
            and self.reddit_username
            and self.reddit_password
            and self.reddit_user_agent
        )

    @property
    def stackexchange_site_list(self) -> tuple[str, ...]:
        sites = [self.stackexchange_site]
        sites.extend(
            site.strip()
            for site in self.stackexchange_sites.split(",")
            if site.strip()
        )
        return tuple(dict.fromkeys(sites))

    @property
    def storage_mode(self) -> str:
        return "mongodb" if self.mongodb_uri else "local_json"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
