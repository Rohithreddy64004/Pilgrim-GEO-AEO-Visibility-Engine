import pytest
from pydantic import SecretStr

from backend.app.config import settings


@pytest.fixture(autouse=True)
def configure_test_api_credentials(monkeypatch):
    monkeypatch.setattr(settings, "api_auth_username", SecretStr("test-operator"))
    monkeypatch.setattr(settings, "api_auth_password", SecretStr("test-password-for-api"))
    monkeypatch.setattr(settings, "allow_metered_operations", False)
    monkeypatch.setattr(settings, "allow_sov_evaluation", False)
    monkeypatch.setattr(settings, "scheduler_enabled", False)
