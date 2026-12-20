import re

from backend.app.models import SourceDiscussion


SCOPE_RULE_VERSION = "stackexchange-haircare-v1"

_DIRECT_HAIRCARE_PATTERNS = (
    r"\bhair wash\b",
    r"\bshampoo\b",
    r"\bscalp care\b",
    r"\bmonitor hair loss\b",
    r"\bhead[- ]hair growth phase\b",
)


def exclusion_reason(source: SourceDiscussion) -> str | None:
    """Conservatively keep scalp-care, scalp-growth education, and hair-loss monitoring."""
    title = source.original_question or source.title
    normalized = title.casefold()

    if re.search(r"\bbody hair\b|\bhirutism\b|\bhirsutism\b", normalized):
        return "About body hair or hirsutism rather than scalp hair."
    if re.search(r"\beyebrow\b", normalized):
        return "About eyebrow hair loss, not scalp hair care."
    if re.search(r"\bchemotherapy\b|\bchemo therapy\b|\bscalp hypothermia\b", normalized):
        return "About a chemotherapy-related medical procedure, not routine hair care."
    if re.search(r"\btransplantation\b|\bhair transplant\b", normalized):
        return "About surgical hair transplantation, outside non-medical hair care."
    if re.search(r"\bfinasteride\b|\bminoxidil\b", normalized):
        return "About prescription hair-loss treatment, not a hair-care routine."
    if re.search(r"\bvitamins?\b|\bbiotin\b|\bbest food\b|\bcreatine\b", normalized):
        return "About nutrition, supplements, or medical monitoring rather than hair care."
    if re.search(
        r"\balcohol\b|\bmasturbation\b|\bdrug abuse\b|\bnicotine\b|\bphlegm\b",
        normalized,
    ):
        return "About a medical cause or substance association, not a hair-care routine."
    if re.search(r"\bhereditary\b", normalized):
        return "About genetic hair-loss prevention, outside non-medical hair care."
    if any(re.search(pattern, normalized) for pattern in _DIRECT_HAIRCARE_PATTERNS):
        return None
    return (
        "Not directly about scalp hair care, scalp-growth education, or hair-loss monitoring."
    )
