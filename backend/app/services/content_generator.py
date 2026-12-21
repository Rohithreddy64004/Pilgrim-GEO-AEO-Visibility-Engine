import re
from pathlib import Path

from backend.app.models import QuestionGroup


UNSAFE_CLAIMS = (
    r"\bcure(?:s|d)?\b",
    r"\bregrow(?:s|n|th)?\b",
    r"\bguarantee(?:s|d)?\b",
    r"\bwill stop hair loss\b",
    r"\breverse hair loss\b",
    r"\bclinically proven\b",
    r"\bfix(?:es|ed)? hair loss\b",
    r"\btreat(?:s|ed|ment)? hair loss\b",
    r"\bprevent(?:s|ed|ion)? hair loss\b",
    r"\bstop(?:s|ped|ping)? hair fall\b",
    r"\brestore(?:s|d)? hair growth\b",
)


def validate_content_safety(content: str) -> None:
    content_without_source_titles = re.sub(
        r"\[[^\]]+\]\(https?://[^/)\s]+\.stackexchange\.com/questions/\d+[^)\s]*\)",
        "",
        content,
        flags=re.IGNORECASE,
    )
    for pattern in UNSAFE_CLAIMS:
        if re.search(pattern, content_without_source_titles, flags=re.IGNORECASE):
            raise ValueError(f"Content contains an unsafe or unsupported hair-loss claim: {pattern}")


def _source_section(group: QuestionGroup, synthetic_mode: bool) -> str:
    if synthetic_mode:
        return (
            "> Demo-mode draft based on synthetic sample questions. No real Reddit discussion "
            "was ingested, so there are no source discussion URLs. Do not publish this draft "
            "as research-backed until replaced with verified sources.\n"
        )
    if not group.example_urls:
        return (
            "> No source discussion URL is available for this question. Add a verified source "
            "before publishing.\n"
        )
    attribution_by_url = {
        attribution.get("source_url", ""): attribution
        for attribution in group.source_attributions
    }
    source_lines = []
    for url in group.example_urls[:5]:
        line = f"- [View source discussion]({url})"
        attribution = attribution_by_url.get(url, {})
        author_name = attribution.get("author_name")
        author_url = attribution.get("author_url")
        license_name = attribution.get("license_name")
        license_url = attribution.get("license_url")
        if author_name and author_url:
            line += f" — by [{author_name}]({author_url})"
        elif author_name:
            line += f" — by {author_name}"
        if license_name and license_url:
            line += f" · licensed under [{license_name}]({license_url})"
        source_lines.append(line)
    links = "\n".join(source_lines)
    return f"### Source discussions\n\n{links}\n"


def _question_specific_note(question: str) -> str:
    lowered = question.casefold()
    if "rosemary" in lowered or "oil" in lowered:
        detail = (
            "For an oil-related question, check the exact product label and intended use. Online "
            "anecdotes do not establish what will suit an individual. Avoid applying a product to "
            "already irritated skin, and stop using it if discomfort occurs."
        )
    elif "shampoo" in lowered or "sensitive scalp" in lowered:
        detail = (
            "For a shampoo or scalp-comfort question, note how your scalp responds and review the "
            "full label. Changing several products at once can make it harder to tell which change "
            "was associated with a reaction."
        )
    elif "routine" in lowered or "how long" in lowered:
        detail = (
            "For a routine-change question, keep a simple dated record and avoid introducing "
            "several new products at the same time. Follow each product's directions and assess "
            "comfort rather than relying on a promised timeline."
        )
    elif "professional" in lowered or "persistent" in lowered or "ask" in lowered:
        detail = (
            "For a professional conversation, bring a timeline, notes about routine changes, and "
            "any scalp symptoms you have noticed. Ask what could explain your own situation and "
            "which next steps are appropriate for you."
        )
    else:
        detail = (
            "For a shedding concern, record when it began and any changes you noticed around that "
            "time. This gives a qualified professional useful context without assuming a cause."
        )
    return f"## A note for this question\n\n{detail}\n"


def _recommended_format(question: str) -> str:
    lowered = question.casefold()
    if "compare" in lowered or "difference" in lowered:
        return "Comparison"
    if "routine" in lowered or "how" in lowered:
        return "Educational guide"
    return "FAQ"


def _search_intent(question: str) -> str:
    lowered = question.casefold()
    if "compare" in lowered or "difference" in lowered:
        return "Comparison / understanding"
    if "how" in lowered or "monitor" in lowered or "track" in lowered:
        return "Practical how-to"
    return "Informational question"


def _target_audience(question: str) -> str:
    lowered = question.casefold()
    if "hair loss" in lowered or "shedding" in lowered:
        return "Adults researching a personal hair-shedding concern"
    return "Readers seeking cautious, non-diagnostic hair-care education"


def build_draft(group: QuestionGroup, synthetic_mode: bool) -> str:
    recommendation_context = (
        f"> Supporting question group: `{group.group_id}` · {group.mentions} source "
        f"mention(s) · latest occurrence {group.latest_date}.\n"
        f"> Recommended format: {_recommended_format(group.question)}.\n"
        f"> Search intent: {_search_intent(group.question)}.\n"
        f"> Target audience: {_target_audience(group.question)}.\n"
        f"> Suggested title: {group.question}\n"
        "> Meta description: A cautious, source-aware explanation for readers who want "
        "practical context without a diagnosis or outcome promise.\n"
        "> Content opportunity: answer this recurring question with clear, cautious guidance "
        "grounded in the linked discussions.\n"
        "> Product relevance: No specific Pilgrim product is recommended because this "
        "workspace has no verified product catalog to check ingredients or benefits.\n"
    )
    draft = f"""# {group.question}

{recommendation_context}

## The short answer

Hair shedding and changes in hair density can have different explanations. A discussion or product label alone cannot identify the cause, so start with careful observation rather than a promise from a product.

{_question_specific_note(group.question)}

## A practical, low-pressure checklist

1. **Write down what changed.** Note when you first noticed the concern, how it has changed, and any changes to your routine. This can make a conversation with a qualified health professional more useful.
2. **Keep the routine understandable.** If you choose to try a new cosmetic product, follow its label and avoid changing several things at once. Stop using it if it causes irritation.
3. **Check the evidence behind claims.** Separate cosmetic claims from medical advice, read the full label, and be cautious of claims that promise a specific outcome.
4. **Get individual advice when needed.** If the change is sudden, persistent, distressing, or accompanied by scalp symptoms, consider speaking with a qualified health professional. They can assess your situation; this article cannot diagnose it.

## What this article does not claim

It does not identify a cause, recommend a particular brand, or promise that a product will change hair growth. Product suitability varies, and a discussion is not a substitute for individual advice.

## Reader prompt

What details about timing, routine changes, or scalp comfort would help you decide what question to ask next?

{_source_section(group, synthetic_mode)}
"""
    validate_content_safety(draft)
    return draft


def generate_content_drafts(
    groups: list[QuestionGroup],
    output_dir: Path,
    synthetic_mode: bool,
) -> list[Path]:
    eligible = [
        group
        for group in groups
        if not synthetic_mode and group.example_urls
    ]
    if len(eligible) < 3:
        return []

    content_dir = output_dir / "content"
    content_dir.mkdir(parents=True, exist_ok=True)
    selected = eligible[:3]
    paths: list[Path] = []
    for index, group in enumerate(selected, start=1):
        draft = build_draft(group, synthetic_mode)
        path = content_dir / f"draft-{index:02d}.md"
        path.write_text(draft, encoding="utf-8")
        paths.append(path)
    return paths
