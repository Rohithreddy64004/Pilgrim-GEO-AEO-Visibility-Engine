from typing import Any

from backend.app.config import Settings, settings
from backend.app.database import DataStore
from backend.app.services.groundsocial_client import GroundsocialClient


def run_controlled_recovery(
    config: Settings = settings,
    store: DataStore | None = None,
    client: GroundsocialClient | None = None,
    preflight_verified: bool = False,
) -> dict[str, Any]:
    raise RuntimeError(
        "Groundsocial recovery is disabled for this project; no provider request was made."
    )
