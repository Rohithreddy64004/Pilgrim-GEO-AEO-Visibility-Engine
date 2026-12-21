import csv
import base64
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.api import routes
from backend.app.config import Settings, settings
from backend.app.database import DataStore
from backend.app.main import app
from backend.app.models import ShareOfVoiceRow
from backend.app.services.exports import (
    SHARE_EVIDENCE_COLUMNS,
    render_visibility_evidence_csv,
)
from backend.app.services.visibility import (
    BUYER_QUESTIONS,
    BRAND_OFFICIAL_DOMAINS,
    BRANDS,
    VisibilityEvaluator,
    brands_cited_in_urls,
    brands_mentioned,
)
from backend.app.services.visibility_runner import run_isolated_sov_evaluation

_AUTH_HEADERS = {
    "Authorization": "Basic "
    + base64.b64encode(b"test-operator:test-password-for-api").decode("ascii")
}


def _response(
    text: str | None,
    *,
    finish_reason: str = "STOP",
    grounding_metadata: dict | None = None,
    citation_metadata: dict | None = None,
    block_reason: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        candidates=[
            SimpleNamespace(
                finish_reason=finish_reason,
                grounding_metadata=grounding_metadata,
                citation_metadata=citation_metadata,
            )
        ],
        prompt_feedback=SimpleNamespace(block_reason=block_reason),
        usage_metadata={"prompt_token_count": 1},
        model_version="fake-model-version",
        response_id="fake-provider-response",
    )


class FakeGemini:
    configured = True
    model = "gemini-offline-test"

    def __init__(self, outcomes=None):
        self.outcomes = list(
            outcomes
            if outcomes is not None
            else [_response("Neutral hair-care guidance.") for _ in BUYER_QUESTIONS]
        )
        self.prompts: list[str] = []

    def generate_content_response(self, prompt):
        self.prompts.append(prompt)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_brand_mentions_reject_generic_words_and_accept_brand_context():
    assert brands_mentioned(
        "The plum is ripe; a minimalist hair-care routine and plum shampoo are popular."
    ) == set()
    assert brands_mentioned("Minimalist is a skincare brand with hair-care products.") == {
        "Minimalist"
    }
    assert brands_mentioned("Plum Goodness makes hair-care products.") == {"Plum"}
    assert brands_mentioned("Pilgrim is a hair-care brand.") == {"Pilgrim"}
    assert brands_mentioned(
        "Mamaearth, The Derma Co, and WOW Skin Science offer skincare products."
    ) == {"Mamaearth", "The Derma Co", "WOW Skin Science"}


def test_only_allowlisted_official_hosts_count_as_brand_citations():
    official = BRAND_OFFICIAL_DOMAINS["Pilgrim"][0]
    urls = [
        f"https://{official}/products/hair",
        "https://example.org/pilgrim.in",
        "https://evilpilgrim.in/products",
    ]
    assert brands_cited_in_urls(urls) == {"Pilgrim"}


def test_legacy_citation_counts_are_not_presented_as_verified():
    row = ShareOfVoiceRow(
        run_date="2026-01-01",
        model="gemini-old",
        brand="Pilgrim",
        answers_mentioning=1,
        total_questions=8,
        question_set_version="old-set",
        run_id="old-run",
        answers_citing_brand=1,
    )
    legacy = routes._share_row_payload(row, {})
    assert legacy["citation_evidence_status"] == "legacy_unverified"
    assert legacy["answers_citing_brand"] is None

    verified = routes._share_row_payload(
        row,
        {"old-run": {"run_id": "old-run", "status": "completed"}},
    )
    assert verified["citation_evidence_status"] == "verified"
    assert verified["answers_citing_brand"] == 1


def test_evidence_export_marks_legacy_citation_state_unverified():
    legacy_record = {
        "question_index": 1,
        "question": "Legacy question",
        "run_id": None,
    }
    current_record = {
        "question_index": 1,
        "question": "Current question",
        "run_id": "current-run",
        "answer_status": "success",
        "citation_status": "citation_metadata_unavailable",
    }

    evidence = list(
        csv.DictReader(
            render_visibility_evidence_csv([legacy_record, current_record]).splitlines()
        )
    )
    legacy_row = next(row for row in evidence if row["question"] == "Legacy question")
    current_row = next(row for row in evidence if row["question"] == "Current question")

    assert legacy_row["answer_status"] == "legacy_unverified"
    assert legacy_row["citation_status"] == "legacy_unverified"
    assert current_row["citation_status"] == "citation_metadata_unavailable"


def test_answer_urls_are_not_promoted_to_citations_without_metadata():
    record = VisibilityEvaluator(FakeGemini([_response(
        "Pilgrim is a hair-care brand. See https://pilgrim.in/products.",
    )])).evaluate_questions(
        run_id="offline-run",
        evaluated_at="2026-01-01T00:00:00+00:00",
    )[0]
    assert record["answer_status"] == "success"
    assert record["brands_mentioned"] == ["Pilgrim"]
    assert record["answer_urls"] == ["https://pilgrim.in/products"]
    assert record["grounding_sources"] == []
    assert record["official_cited_brands"] == []
    assert record["citation_status"] == "citation_metadata_unavailable"
    assert record["grounding_metadata_available"] is False


def test_grounding_metadata_and_official_domains_are_preserved():
    metadata = {
        "grounding_chunks": [
            {"web": {"uri": "https://pilgrim.in/hair", "title": "Official Pilgrim"}}
        ]
    }
    records = VisibilityEvaluator(
        FakeGemini([_response("Pilgrim is a hair-care brand.", grounding_metadata=metadata)])
    ).evaluate_questions(
        run_id="grounded-run",
        evaluated_at="2026-01-01T00:00:00+00:00",
    )
    record = records[0]
    assert record["grounding_metadata_available"] is True
    assert record["grounding_metadata"] == metadata
    assert record["official_cited_brands"] == ["Pilgrim"]
    assert record["question_id"] == "q01"
    assert record["citation_domains"] == ["pilgrim.in"]
    assert record["brand_mention_evidence"]["Pilgrim"][0].startswith(
        "Pilgrim is a hair-care brand."
    )
    assert record["citation_status"] == "official_brand_website_cited"
    assert record["grounding_sources"] == [
        {
            "url": "https://pilgrim.in/hair",
            "source_type": "grounding_web",
            "title": "Official Pilgrim",
        }
    ]


def test_url_path_brand_lookalike_is_not_an_official_citation():
    metadata = {
        "grounding_chunks": [
            {"web": {"uri": "https://example.org/pilgrim.in", "title": "Unrelated"}}
        ]
    }
    record = VisibilityEvaluator(
        FakeGemini([_response("Neutral answer.", grounding_metadata=metadata)])
    ).evaluate_questions(
        run_id="lookalike-run",
        evaluated_at="2026-01-01T00:00:00+00:00",
    )[0]
    assert record["official_cited_brands"] == []
    assert record["citation_status"] == "other_url_present"


def test_answer_statuses_distinguish_success_failure_refusal_empty_and_incomplete():
    outcomes = [
        _response("A neutral answer."),
        RuntimeError("offline provider error"),
        _response("Blocked", finish_reason="SAFETY"),
        _response("  "),
        _response("Partial answer", finish_reason="MAX_TOKENS"),
        *[_response("A neutral answer.") for _ in range(len(BUYER_QUESTIONS) - 5)],
    ]
    evaluator = VisibilityEvaluator(FakeGemini(outcomes))
    records = evaluator.evaluate_questions(
        run_id="status-run",
        evaluated_at="2026-01-01T00:00:00+00:00",
    )
    assert [record["answer_status"] for record in records[:5]] == [
        "success",
        "failed",
        "refused",
        "empty",
        "incomplete",
    ]
    assert records[1]["error_type"] == "RuntimeError"
    assert records[1]["answer_text"] is None
    assert evaluator.aggregate(
        records,
        run_id="status-run",
        evaluated_at="2026-01-01T00:00:00+00:00",
    ) == []


def test_partial_run_persists_each_question_without_creating_aggregate(tmp_path):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    fake = FakeGemini(
        [
            *[_response("Neutral hair-care guidance.") for _ in range(3)],
            RuntimeError("provider unavailable"),
            *[_response("Neutral hair-care guidance.") for _ in range(len(BUYER_QUESTIONS) - 4)],
        ]
    )

    run = run_isolated_sov_evaluation(fake, store, config.output_dir)
    persisted_run = store.get_all("visibility_runs")[0]
    answers = store.get_all("visibility_responses")

    assert run["status"] == "partial"
    assert persisted_run["failed_questions"] == 1
    assert persisted_run["successful_questions"] == len(BUYER_QUESTIONS) - 1
    assert len(answers) == len(BUYER_QUESTIONS)
    assert store.get_all("share_of_voice") == []
    assert run["aggregate_written"] is False
    assert (config.output_dir / "share_of_voice_evidence.csv").exists()


def test_repeated_complete_runs_keep_history_and_csv_schemas_separate(tmp_path):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    first = run_isolated_sov_evaluation(FakeGemini(), store, config.output_dir)
    second = run_isolated_sov_evaluation(FakeGemini(), store, config.output_dir)

    assert first["run_id"] != second["run_id"]
    assert len(store.get_all("visibility_runs")) == 2
    assert len(store.get_all("visibility_responses")) == 2 * len(BUYER_QUESTIONS)
    assert len(store.get_all("share_of_voice")) == 2 * len(BRANDS)

    with (config.output_dir / "share_of_voice_evidence.csv").open(
        encoding="utf-8",
        newline="",
    ) as file:
        reader = csv.DictReader(file)
        assert tuple(reader.fieldnames or ()) == SHARE_EVIDENCE_COLUMNS
        evidence = list(reader)
    assert len(evidence) == 2 * len(BUYER_QUESTIONS)
    assert {row["run_id"] for row in evidence} == {first["run_id"], second["run_id"]}


def test_isolated_endpoint_requires_both_gates_before_initializing_provider(monkeypatch):
    monkeypatch.setattr(settings, "allow_metered_operations", True)
    monkeypatch.setattr(settings, "allow_sov_evaluation", False)
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(
        routes,
        "GeminiService",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not initialize")),
    )
    monkeypatch.setattr(
        routes,
        "get_store",
        lambda: (_ for _ in ()).throw(AssertionError("must not access persistence")),
    )

    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.post("/share-of-voice/run")

    assert response.status_code == 503
    assert "ALLOW_SOV_EVALUATION" in response.json()["detail"]


def test_read_endpoints_expose_legacy_status_and_detailed_csv_header(monkeypatch):
    row = ShareOfVoiceRow(
        run_date="2026-01-01",
        model="gemini-old",
        brand="Pilgrim",
        answers_mentioning=1,
        total_questions=8,
        question_set_version="old-set",
        run_id="old-run",
        answers_citing_brand=1,
    )

    class FakeStore:
        def get_all(self, collection_name):
            if collection_name == "share_of_voice":
                return [{**row.model_dump(mode="json"), "row_id": "old-run|Pilgrim"}]
            return []

    monkeypatch.setattr(settings, "scheduler_enabled", False)
    monkeypatch.setattr(settings, "allow_metered_operations", False)
    monkeypatch.setattr(settings, "allow_sov_evaluation", False)
    monkeypatch.setattr(settings, "retry_attempts", 3)
    monkeypatch.setattr(routes, "get_store", lambda: FakeStore())

    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/share-of-voice")
        evidence = client.get("/exports/share-of-voice-evidence.csv")

    assert response.status_code == evidence.status_code == 200
    data = response.json()
    assert data["run_enabled"] is False
    assert data["max_request_attempts"] == 24
    assert data["rows"][0]["citation_evidence_status"] == "legacy_unverified"
    assert data["rows"][0]["answers_citing_brand"] is None
    assert data["runs"] == []
    assert tuple(next(csv.reader(evidence.text.splitlines()))) == SHARE_EVIDENCE_COLUMNS
