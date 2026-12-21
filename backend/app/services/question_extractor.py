import hashlib
from html import unescape
import json
import re
from typing import Any

from backend.app.models import QuestionMention, SourceDiscussion
from backend.app.services.gemini_service import GeminiService


def _mention_id(source_id: str, question: str) -> str:
    digest = hashlib.sha256(f"{source_id}\0{question.casefold()}".encode("utf-8")).hexdigest()[:20]
    return f"mention-{digest}"


def _parse_json_array(response_text: str) -> list[dict[str, Any]]:
    start = response_text.find("[")
    end = response_text.rfind("]")
    if start < 0 or end < start:
        raise ValueError("Gemini question extraction did not return a JSON array")
    parsed = json.loads(response_text[start : end + 1])
    if not isinstance(parsed, list) or any(not isinstance(item, dict) for item in parsed):
        raise ValueError("Gemini question extraction returned an invalid JSON array")
    return parsed


class QuestionExtractor:
    def __init__(self, gemini: GeminiService | None = None) -> None:
        self.gemini = gemini

    @staticmethod
    def _mention(source: SourceDiscussion, question: str) -> QuestionMention:
        site = source.provenance.get("site")
        return QuestionMention(
            mention_id=_mention_id(source.source_id, question),
            source_id=source.source_id,
            provider_id=source.provider_id,
            original_title=unescape(source.title),
            site=site if isinstance(site, str) else "",
            source_url=source.source_url,
            question=question,
            published_at=source.published_at,
            source_type=source.source_type,
            platform=source.platform,
            provenance=source.provenance,
        )

    def extract(self, sources: list[SourceDiscussion]) -> list[QuestionMention]:
        if not sources:
            return []
        if self.gemini and self.gemini.configured:
            return self._extract_with_gemini(sources)
        return self._extract_heuristically(sources)

    def extract_source_titles(self, sources: list[SourceDiscussion]) -> list[QuestionMention]:
        """Create exact, source-backed mentions without invoking an external model."""
        mentions: dict[str, QuestionMention] = {}
        for source in sources:
            title = unescape(source.original_question or source.title)
            if not title:
                continue
            mention = self._mention(source, title)
            mentions[mention.mention_id] = mention
        return list(mentions.values())

    def _extract_with_gemini(self, sources: list[SourceDiscussion]) -> list[QuestionMention]:
        source_payload = [
            {
                "source_id": source.source_id,
                "original_question": source.original_question,
                "title": source.title,
                "text": source.text,
            }
            for source in sources
        ]
        prompt = (
            "Extract only genuine customer questions that are explicitly asked or clearly implied "
            "by the supplied discussion. Do not add product or medical claims. Return a JSON array "
            'with objects {"source_id": "...", "questions": ["..."]}; use only supplied source IDs. '
            f"Discussions: {json.dumps(source_payload, ensure_ascii=False)}"
        )
        response = self.gemini.generate_text(prompt)
        rows = _parse_json_array(response)
        source_map = {source.source_id: source for source in sources}
        mentions: dict[str, QuestionMention] = {}
        for row in rows:
            source_id = row.get("source_id")
            source = source_map.get(str(source_id))
            questions = row.get("questions")
            if source is None or not isinstance(questions, list):
                raise ValueError("Gemini question extraction referenced an unknown source or invalid questions")
            for candidate in questions:
                question = re.sub(r"\s+", " ", str(candidate)).strip()
                if not question or len(question) > 240:
                    continue
                if not question.endswith("?"):
                    question += "?"
                mention = self._mention(source, question)
                mentions[mention.mention_id] = mention
        return list(mentions.values())

    def _extract_heuristically(self, sources: list[SourceDiscussion]) -> list[QuestionMention]:
        mentions: dict[str, QuestionMention] = {}
        for source in sources:
            title = re.sub(
                r"\s+",
                " ",
                source.original_question or source.title,
            ).strip()
            text_questions = re.findall(r"[^.!?\n]*\?+", source.text)
            candidates = [title] if "?" in title else [match.strip() for match in text_questions]
            if not candidates and title:
                candidates = [f"What should I know about {title.rstrip('.')}?"]
            for candidate in candidates:
                question = re.sub(r"\s+", " ", candidate).strip()
                if not question or len(question) > 240:
                    continue
                if not question.endswith("?"):
                    question += "?"
                mention = self._mention(source, question)
                mentions[mention.mention_id] = mention
        return list(mentions.values())
