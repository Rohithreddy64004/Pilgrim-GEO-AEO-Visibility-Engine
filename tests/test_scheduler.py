from apscheduler.triggers.cron import CronTrigger
from pydantic import SecretStr

from backend.app.config import Settings
from backend.app.services import scheduler as scheduler_module
from backend.app.services.scheduler import create_scheduler


def test_scheduler_is_disabled_without_both_opt_ins():
    scheduler = create_scheduler(
        Settings(
            _env_file=None,
            scheduler_enabled=True,
            allow_metered_operations=False,
        )
    )

    assert scheduler is None


def test_scheduler_is_disabled_without_api_auth_configuration():
    scheduler = create_scheduler(
        Settings(
            _env_file=None,
            scheduler_enabled=True,
            allow_metered_operations=True,
        )
    )
    assert scheduler is None


def test_scheduler_uses_configured_weekly_utc_window_without_running_pipeline():
    scheduler = create_scheduler(
        Settings(
            _env_file=None,
            scheduler_enabled=True,
            allow_metered_operations=True,
            api_auth_username=SecretStr("operator"),
            api_auth_password=SecretStr("a-long-password"),
            pipeline_schedule_day_of_week="wed",
            pipeline_schedule_hour_utc=17,
        )
    )

    assert scheduler is not None
    pending_job = scheduler._pending_jobs[0][0]
    assert pending_job.id == "pilgrim_geo_pipeline"
    assert isinstance(pending_job.trigger, CronTrigger)
    assert str(pending_job.trigger) == "cron[day_of_week='wed', hour='17', minute='0']"


def test_scheduled_pipeline_is_gate_protected(monkeypatch):
    calls = []
    monkeypatch.setattr(
        scheduler_module,
        "run_pipeline",
        lambda: calls.append("called") or "pipeline-result",
    )
    disabled = Settings(
        _env_file=None,
        scheduler_enabled=False,
        allow_metered_operations=True,
        api_auth_username=SecretStr("operator"),
        api_auth_password=SecretStr("a-long-password"),
    )
    enabled = Settings(
        _env_file=None,
        scheduler_enabled=True,
        allow_metered_operations=True,
        api_auth_username=SecretStr("operator"),
        api_auth_password=SecretStr("a-long-password"),
    )

    assert scheduler_module.run_scheduled_pipeline(disabled) is None
    assert scheduler_module.run_scheduled_pipeline(enabled) == "pipeline-result"
    assert calls == ["called"]
