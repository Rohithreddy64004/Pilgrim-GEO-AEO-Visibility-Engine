import logging
import time
from collections.abc import Callable
from typing import Any

from google import genai
from google.genai.errors import APIError
from google.genai import types


logger = logging.getLogger(__name__)


class GeminiService:
    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-2.5-flash",
        embedding_model: str = "gemini-embedding-001",
        retry_attempts: int = 3,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.embedding_model = embedding_model
        self.retry_attempts = retry_attempts
        self.client = client or (genai.Client(api_key=api_key) if api_key else None)

    @property
    def configured(self) -> bool:
        return self.client is not None

    def _call_with_retries(self, operation: Callable[[], Any], operation_name: str) -> Any:
        for attempt in range(1, self.retry_attempts + 1):
            try:
                return operation()
            except APIError as error:
                status_code = getattr(error, "code", None)
                retryable = status_code == 429 or (
                    isinstance(status_code, int) and status_code >= 500
                )
                if not retryable or attempt == self.retry_attempts:
                    raise
                logger.warning(
                    "gemini_api_retry",
                    extra={
                        "attempt": attempt,
                        "operation": operation_name,
                        "model": self.model,
                        "status_code": status_code,
                    },
                )
                time.sleep(min(2 ** (attempt - 1), 8))
        raise RuntimeError("Gemini request retry loop ended unexpectedly")

    def generate_text(self, prompt: str) -> str:
        response = self.generate_content_response(prompt)
        text = response.text
        if not text or not text.strip():
            raise RuntimeError(f"Gemini returned an empty response for model {self.model}")
        return text.strip()

    def generate_content_response(self, prompt: str) -> Any:
        if self.client is None:
            raise RuntimeError("GEMINI_API_KEY is required for model-generated content")
        return self._call_with_retries(
            lambda: self.client.models.generate_content(model=self.model, contents=prompt),
            "generate_content",
        )

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self.client is None:
            raise RuntimeError("GEMINI_API_KEY is required for semantic embeddings")
        response = self._call_with_retries(
            lambda: self.client.models.embed_content(
                model=self.embedding_model,
                contents=texts,
                config=types.EmbedContentConfig(task_type="CLUSTERING"),
            ),
            "embed_content",
        )
        embeddings = response.embeddings or []
        if len(embeddings) != len(texts):
            raise RuntimeError("Gemini returned an unexpected number of question embeddings")
        vectors = [list(embedding.values or []) for embedding in embeddings]
        if any(not vector for vector in vectors):
            raise RuntimeError("Gemini returned an empty question embedding")
        return vectors
