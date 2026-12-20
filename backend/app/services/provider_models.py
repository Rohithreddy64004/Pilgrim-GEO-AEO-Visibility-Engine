from dataclasses import dataclass, field
from typing import Any

from backend.app.models import SourceDiscussion


@dataclass
class SourceFetchResult:
    discussions: list[SourceDiscussion] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
