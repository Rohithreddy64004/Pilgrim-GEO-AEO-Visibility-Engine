import logging
from functools import partial

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.app.config import Settings, settings
from backend.app.services.pipeline import run_pipeline


logger = logging.getLogger(__name__)


def _run_scheduled_pipeline_for_owner(
    config: Settings,
    expected_owner: str,
) -> object | None:
    if (
        config.scheduler_owner != expected_owner
        or not config.scheduler_enabled
        or not config.allow_metered_operations
        or not config.api_auth_configured
    ):
        logger.info(
            "scheduled_pipeline_disabled",
            extra={
                "scheduler_enabled": config.scheduler_enabled,
                "metered_operations_enabled": config.allow_metered_operations,
                "api_auth_configured": config.api_auth_configured,
                "scheduler_owner": config.scheduler_owner,
                "expected_owner": expected_owner,
            },
        )
        return None
    return run_pipeline()


def run_scheduled_pipeline(config: Settings = settings) -> object | None:
    return _run_scheduled_pipeline_for_owner(config, "render_cron")


def _run_apscheduler_pipeline(config: Settings) -> object | None:
    return _run_scheduled_pipeline_for_owner(config, "apscheduler")


def create_scheduler(config: Settings = settings) -> BackgroundScheduler | None:
    if (
        config.scheduler_owner != "apscheduler"
        or not config.scheduler_enabled
        or not config.allow_metered_operations
        or not config.api_auth_configured
    ):
        logger.info(
            "scheduler_disabled",
            extra={
                "scheduler_enabled": config.scheduler_enabled,
                "metered_operations_enabled": config.allow_metered_operations,
                "api_auth_configured": config.api_auth_configured,
                "scheduler_owner": config.scheduler_owner,
            },
        )
        return None

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        partial(_run_apscheduler_pipeline, config),
        trigger=CronTrigger(
            day_of_week=config.pipeline_schedule_day_of_week,
            hour=config.pipeline_schedule_hour_utc,
            minute=0,
            timezone="UTC",
        ),
        id="pilgrim_geo_pipeline",
        name="Pilgrim GEO/AEO recurring pipeline",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
        replace_existing=True,
    )
    return scheduler
