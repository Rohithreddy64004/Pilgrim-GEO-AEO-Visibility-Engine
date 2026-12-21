from html import unescape
import re

from backend.app.models import SourceDiscussion


SCOPE_RULE_VERSION = "stackexchange-haircare-v7"

_DIRECT_HAIRCARE_PATTERNS = (
    r"\bhair wash\b",
    r"\bhair washing\b",
    r"\bshampoo\b",
    r"\bscalp care\b",
    r"\bscalp\b",
    r"\bdandruff\b",
    r"\bmonitor hair loss\b",
    r"\bhead[- ]hair growth phase\b",
    r"\bhair fall\b",
    r"\bhair shedding\b",
    r"\bhair loss\b",
    r"\bhair growth\b",
    r"\bhair breakage\b",
    r"\bhair oil\b",
    r"\bhair care\b",
    r"\bhair routine\b",
    r"\bhair follicle\b",
    r"\bhair density\b",
    r"\bhair texture\b",
    r"\bhair styling\b",
    r"\bhair dye\b",
    r"\bhair conditioner\b",
    r"\bhair mask\b",
    r"\bhair serum\b",
    r"\bhair products\b",
    r"\bhair regrowth\b",
    r"\bhair root\b",
    r"\bhair color\b",
    r"\bscalp itching\b",
    r"\bscalp dryness\b",
    r"\bscalp psoriasis\b",
    r"\balopecia\b",
)


def exclusion_reason(source: SourceDiscussion) -> str | None:
    """Conservatively keep scalp-care, scalp-growth education, and hair-loss monitoring."""
    title = unescape(source.original_question or source.title)
    normalized = title.casefold()

    if re.search(r"\bnuclear submarine\b", normalized):
        return "Not about scalp hair care or a hair-care routine."
    if re.search(
        r"\b(?:carpet|upholstery|hardwood|porcelain sink|polymarble|"
        r"cultured marble|wet[- ]?vac|hair dye stains?|horn[- ]comb)\b",
        normalized,
    ):
        return "About household cleaning or accessories rather than scalp hair care."
    if re.search(
        r"\b(?:emulsifier|viscosity|formulation|composition)\b|\bborax\b",
        normalized,
    ):
        return "About technical product formulation rather than a consumer hair-care question."
    if re.search(
        r"\b(?:tissue expander|implant|laceration|infection|tinea|ringworm|"
        r"lice|pediculosis|electrode|neuronal|brain)\b",
        normalized,
    ):
        return "About a medical condition or procedure, not routine hair care."
    if re.search(r"\bblood supply\b|\bblood flow\b", normalized):
        return "About a medical cause rather than a hair-care choice."
    if re.search(r"\bbody hair\b|\bhirutism\b|\bhirsutism\b", normalized):
        return "About body hair or hirsutism rather than scalp hair."
    if re.search(
        r"\b(?:hairy\s+(?:than|body)|body parts?|epilation|plucking)\b",
        normalized,
    ):
        return "About body-hair grooming rather than scalp hair care."
    if re.search(r"\beyebrow\b", normalized):
        return "About eyebrow hair loss, not scalp hair care."
    if re.search(r"\bchemotherapy\b|\bchemo therapy\b|\bscalp hypothermia\b", normalized):
        return "About a chemotherapy-related medical procedure, not routine hair care."
    if re.search(r"\btransplant(?:ation)?\b", normalized):
        return "About surgical hair transplantation, outside non-medical hair care."
    if re.search(
        r"\b(?:gene|genes|genetic|genetics|hereditary|inherit(?:ance|ed)|"
        r"crispr|melanocytes?|melanin|pigment|gr[ae]y)\b",
        normalized,
    ):
        return "About hair genetics or pigmentation rather than hair-care choices."
    if re.search(r"\bhair colou?r\b", normalized) and re.search(
        r"\b(?:number of (?:hair )?follicles|follicle count|inheritance|genetic)\b",
        normalized,
    ):
        return "About hair genetics or pigmentation rather than hair-care choices."
    if re.search(
        r"\b(?:ear hair|hairs? in the ear|follicle to absorb|absorb substances|"
        r"hair follicle miniaturi[sz]ation|absorbed by (?:the )?(?:hair|scalp)|"
        r"hair absorption)\b",
        normalized,
    ):
        return "About non-scalp hair or hair-follicle biology, not scalp hair care."
    if re.search(
        r"\bfinasteride\b|\bminoxidil\b|\bandrogenetic\b|\bvasodilators?\b|"
        r"\bmonistat\b|\bphototherapy\b|\binfra[- ]?red\b|"
        r"\blight\s+(?:therapy|treatment)\b",
        normalized,
    ):
        return "About prescription hair-loss treatment, not a hair-care routine."
    if re.search(
        r"\bvit(?:amin|main)s?\b|\bbiotin\b|\bbest food\b|\bcreatine\b|"
        r"\bsaw palmetto\b|\byeast\b|\bsupplements?\b|"
        r"\bdietary\b|\bnutrition\b",
        normalized,
    ):
        return "About nutrition, supplements, or medical monitoring rather than hair care."
    if re.search(
        r"\b(?:treatments?\b|treating\b|therapy\b|mechanism of action|"
        r"prove the effectiveness|worked for|cure|curing)\b",
        normalized,
    ):
        return "About medical treatment efficacy rather than routine hair-care choices."
    if re.search(
        r"\balcohol\b|\bmasturbation\b|\bdrug abuse\b|\bnicotine\b|\bphlegm\b|"
        r"\bbody[- ]?building\b",
        normalized,
    ):
        return "About a medical cause or substance association, not a hair-care routine."
    if re.search(r"\b(?:sales|advertising|marketing campaign)\b", normalized):
        return "About product marketing rather than a consumer hair-care question."
    if re.search(r"\bskin['’]?s? oils\b", normalized):
        return "Primarily about skin oil production, not scalp hair care."
    if re.search(r"\bbody heat\b", normalized):
        return "About body temperature rather than a scalp hair-care question."
    if re.search(r"\bacne\b|\brazor[- ]burn\b|\bwrinkl(?:e|ing)\b", normalized):
        return "Primarily about unrelated skin concerns, not scalp hair care."
    if re.search(r"\bstrange\b|\bweird\b|\bbehavior\b", normalized):
        return "Too vague to identify a specific scalp hair-care question."
    if any(re.search(pattern, normalized) for pattern in _DIRECT_HAIRCARE_PATTERNS):
        return None
    return (
        "Not directly about scalp hair care, scalp-growth education, or hair-loss monitoring."
    )
