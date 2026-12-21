import csv
import base64
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.app.api import routes as api_routes
from backend.app.config import Settings, settings
from backend.app.database import DataStore
from backend.app.main import app
from backend.app.models import PipelineRun, QuestionGroup, QuestionMention, SourceDiscussion
from backend.app.services.content_generator import (
    build_draft,
    generate_content_drafts,
    validate_content_safety,
)
from backend.app.services.provider_models import SourceFetchResult
from backend.app.services.exports import QUESTION_COLUMNS, write_questions_csv
from backend.app.services.gemini_service import GeminiService
from backend.app.services.pipeline import PipelineRunner
from backend.app.services.question_extractor import QuestionExtractor
from backend.app.services.question_grouper import QuestionGrouper, normalize_question
from backend.app.services.question_scope import SCOPE_RULE_VERSION
from backend.app.services.visibility import (
    BRANDS,
    VisibilityEvaluator,
    brands_cited_in_urls,
    calculate_share_rows,
    extract_cited_urls,
    share_percentage,
)

_AUTH_HEADERS = {
    "Authorization": "Basic "
    + base64.b64encode(b"test-operator:test-password-for-api").decode("ascii")
}


def test_source_deduplication_is_stable(tmp_path):
    config = Settings(_env_file=None, data_dir=tmp_path / "data")
    store = DataStore(config)
    record = {
        "source_id": "t3_example",
        "source_url": "https://www.reddit.com/r/haircare/comments/example",
        "title": "Why is my hair shedding?",
    }

    assert store.upsert_many("sources", "source_id", [record]) == 1
    assert store.upsert_many("sources", "source_id", [record, record]) == 0
    assert len(store.get_all("sources")) == 1


def test_pipeline_lock_prevents_concurrent_owner_and_releases_cleanly(tmp_path):
    config = Settings(_env_file=None, data_dir=tmp_path / "data")
    store = DataStore(config)

    assert store.acquire_pipeline_lock("owner-1") is True
    assert store.acquire_pipeline_lock("owner-2") is False
    assert store.release_pipeline_lock("owner-1") is True
    assert store.acquire_pipeline_lock("owner-2") is True
    assert store.release_pipeline_lock("owner-2") is True


def test_question_grouper_combines_similar_questions_and_keeps_source_urls():
    mentions = [
        QuestionMention(
            mention_id="m1",
            source_id="s1",
            source_url="https://source.example/post/1",
            question="Why is my hair falling out?",
            published_at="2026-12-10T00:00:00+00:00",
            source_type="groundsocial",
            platform="reddit",
        ),
        QuestionMention(
            mention_id="m2",
            source_id="s2",
            source_url="https://source.example/post/2",
            question="Why does my hair fall out?",
            published_at="2026-12-12T00:00:00+00:00",
            source_type="groundsocial",
            platform="stackexchange",
        ),
        QuestionMention(
            mention_id="m3",
            source_id="s3",
            source_url="https://source.example/post/3",
            question="How should I choose a gentle shampoo?",
            published_at="2026-12-15T00:00:00+00:00",
            source_type="groundsocial",
        ),
    ]

    groups = QuestionGrouper().group(mentions)

    assert len(groups) == 2
    hair_loss_group = next(group for group in groups if group.mentions == 2)
    assert set(hair_loss_group.example_urls) == {
        "https://source.example/post/1",
        "https://source.example/post/2",
    }
    assert hair_loss_group.latest_date == "2026-12-12"
    assert hair_loss_group.question_variations == [
        "Why does my hair fall out?",
        "Why is my hair falling out?",
    ]
    assert hair_loss_group.platform_distribution == {"reddit": 1, "stackexchange": 1}
    assert hair_loss_group.confidence is not None
    assert hair_loss_group.grouping_method == "lexical"
    assert len(hair_loss_group.grouping_evidence) == 1


def test_question_normalization_is_deterministic_and_reproducible():
    assert normalize_question("  Why—is my hair FALLING?! ") == (
        "why is my hair falling"
    )
    assert normalize_question("What&#39;s in shampoo?") == "what s in shampoo"
    mentions = [
        QuestionMention(
            mention_id="m1",
            source_id="s1",
            question="Why—is my hair FALLING?!",
            published_at="2026-12-10T00:00:00+00:00",
            source_type="stackexchange",
        ),
        QuestionMention(
            mention_id="m2",
            source_id="s2",
            question="Why is my hair falling?",
            published_at="2026-12-12T00:00:00+00:00",
            source_type="stackexchange",
        ),
    ]

    first = QuestionGrouper().group(
        mentions,
        as_of_date=date(2026, 12, 20),
    )
    second = QuestionGrouper().group(
        mentions,
        as_of_date=date(2026, 12, 20),
    )

    assert len(first) == 1
    assert first[0].group_id == second[0].group_id


def test_question_grouper_uses_embeddings_for_semantic_similarity():
    mentions = [
        QuestionMention(
            mention_id=f"m{index}",
            source_id=f"s{index}",
            question=question,
            published_at="2026-12-12T00:00:00+00:00",
            source_type="groundsocial",
        )
        for index, question in enumerate(
            (
                "How can I reduce hair shedding?",
                "What helps with hair fall?",
                "How should I choose a shampoo?",
            ),
            start=1,
        )
    ]

    groups = QuestionGrouper().group(
        mentions,
        embeddings=[[1.0, 0.0], [0.98, 0.02], [0.0, 1.0]],
    )

    assert sorted(group.mentions for group in groups) == [1, 2]


def test_question_grouper_ranks_newer_equal_frequency_groups_first():
    mentions = [
        QuestionMention(
            mention_id="older",
            source_id="older",
            question="How can I compare hair products?",
            published_at="2026-11-01T00:00:00+00:00",
            source_type="groundsocial",
        ),
        QuestionMention(
            mention_id="newer",
            source_id="newer",
            question="How should I choose a shampoo?",
            published_at="2026-12-18T00:00:00+00:00",
            source_type="reddit",
        ),
    ]

    groups = QuestionGrouper().group(mentions)

    assert groups[0].latest_date == "2026-12-18"


def test_question_grouper_counts_distinct_source_records():
    mentions = [
        QuestionMention(
            mention_id=f"m{index}",
            source_id="same-source",
            source_url="https://source.example/post/1",
            question="How should I monitor hair loss?",
            published_at="2026-12-18T00:00:00+00:00",
            source_type="stackexchange",
            platform="Stack Exchange (medicalsciences)",
        )
        for index in (1, 2)
    ]

    [group] = QuestionGrouper().group(mentions)

    assert group.mentions == 1
    assert group.source_ids == ["same-source"]
    assert group.platform_distribution == {"Stack Exchange (medicalsciences)": 1}


def test_question_grouper_deduplicates_exact_stackexchange_crossposts_for_frequency():
    mentions = [
        QuestionMention(
            mention_id=f"m{index}",
            source_id=f"stackexchange-{site}-{index}",
            source_url=f"https://{site}.stackexchange.com/questions/{index}/hair-loss",
            original_title="How should I monitor hair loss?",
            question="How should I monitor hair loss?",
            published_at="2026-12-18T00:00:00+00:00",
            source_type="stackexchange",
            platform=f"Stack Exchange ({site})",
            site=site,
            provenance={"site": site},
        )
        for index, site in enumerate(
            ("health", "medicalsciences", "medicalsciences"),
            start=1,
        )
    ]

    [group] = QuestionGrouper().group(mentions)

    assert group.mentions == 2
    assert len(group.source_ids) == 3
    assert len(group.example_urls) == 3


def test_question_extraction_preserves_source_question_and_provenance():
    source = SourceDiscussion(
        source_id="stackexchange-health-17",
        provider_id="17",
        source_url="https://health.example/questions/17",
        title="Hair shedding concerns",
        original_question="Why is my hair shedding?",
        published_at="2026-12-18T00:00:00+00:00",
        source_type="stackexchange",
        platform="Stack Exchange (health)",
        provenance={"site": "health"},
    )

    mentions = QuestionExtractor().extract([source])

    assert len(mentions) == 1
    assert mentions[0].question == "Why is my hair shedding?"
    assert mentions[0].source_id == source.source_id
    assert mentions[0].source_url == source.source_url
    assert mentions[0].provenance == source.provenance
    assert mentions[0].provider_id == source.provider_id
    assert mentions[0].original_title == source.title
    assert mentions[0].site == "health"


def test_questions_csv_has_required_schema(tmp_path):
    group = QuestionGroup(
        group_id="q1",
        question="How should I choose a shampoo?",
        mentions=2,
        latest_date="2026-12-12",
        example_urls=["https://source.example/post/1"],
    )

    path = write_questions_csv([group], tmp_path)

    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        assert tuple(reader.fieldnames or ()) == QUESTION_COLUMNS
        assert next(reader)["group_id"] == "q1"


def test_gemini_sdk_is_called_through_mocked_client():
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(text="A grounded answer.")
        client.models.embed_content.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.2, 0.8])]
        )
        gemini = GeminiService(api_key=None, model="gemini-test", client=client)

        assert gemini.generate_text("Question") == "A grounded answer."
        assert gemini.embed_texts(["Question"]) == [[0.2, 0.8]]
        client.models.generate_content.assert_called_once_with(
            model="gemini-test",
            contents="Question",
        )
        embed_call = client.models.embed_content.call_args.kwargs
        assert embed_call["model"] == "gemini-embedding-001"
        assert embed_call["contents"] == ["Question"]


def test_share_of_voice_counts_answers_not_raw_mentions():
    rows = calculate_share_rows(
        [
            "I would compare Pilgrim's hair-care products and the Minimalist skincare brand.",
            "Minimalist skincare brand is mentioned here twice: Minimalist.",
        ],
        model="gemini-test",
        run_date="2026-12-20",
    )

    minimalist = next(row for row in rows if row.brand == "Minimalist")
    pilgrim = next(row for row in rows if row.brand == "Pilgrim")
    assert tuple(row.brand for row in rows) == BRANDS
    assert minimalist.answers_mentioning == 2
    assert minimalist.total_questions == 2
    assert share_percentage(minimalist) == 100.0
    assert share_percentage(pilgrim) == 50.0


def test_visibility_persists_separate_mentions_and_explicit_brand_citations():
    answer = "Pilgrim is a hair-care brand. See https://pilgrim.in/products/hair."
    citations = extract_cited_urls(answer)
    cited_brands = brands_cited_in_urls(
        ["https://pilgrim.in/products/hair", "https://example.org/pilgrim.in"]
    )
    rows = calculate_share_rows(
        [answer],
        model="gemini-test",
        run_date="2026-12-20",
        run_id="evaluation-1",
        evaluated_at="2026-12-20T12:00:00+00:00",
        cited_brands_by_answer=[cited_brands],
    )

    pilgrim = next(row for row in rows if row.brand == "Pilgrim")
    minimalist = next(row for row in rows if row.brand == "Minimalist")
    assert citations == ["https://pilgrim.in/products/hair"]
    assert pilgrim.answers_mentioning == 1
    assert pilgrim.answers_citing_brand == 1
    assert minimalist.answers_mentioning == 0
    assert minimalist.answers_citing_brand == 0
    assert pilgrim.run_id == "evaluation-1"


def test_visibility_evaluator_keeps_exact_question_answer_and_run_evidence():
    class FakeGemini:
        configured = True
        model = "gemini-test"

        def generate_content_response(self, prompt):
            return SimpleNamespace(
                text="Pilgrim is a hair-care brand.",
                candidates=[
                    SimpleNamespace(
                        finish_reason="STOP",
                        grounding_metadata={
                            "grounding_chunks": [
                                {"web": {"uri": "https://pilgrim.in/hair", "title": "Pilgrim"}}
                            ]
                        },
                        citation_metadata=None,
                    )
                ],
                prompt_feedback=None,
                usage_metadata=None,
                model_version="gemini-test",
                response_id="provider-response",
            )

    rows, responses = VisibilityEvaluator(FakeGemini()).evaluate()

    assert len(rows) == len(BRANDS)
    assert len(responses) == 8
    assert all(response["question"] and response["answer_text"] for response in responses)
    assert all(
        response["grounding_sources"][0]["url"] == "https://pilgrim.in/hair"
        for response in responses
    )
    assert {row.run_id for row in rows} == {responses[0]["run_id"]}
    assert next(row for row in rows if row.brand == "Pilgrim").answers_citing_brand == 8


def test_content_drafts_are_safe_source_grounded_and_exactly_three(tmp_path):
    groups = [
        QuestionGroup(
            group_id=f"q{index}",
            question=f"How can I assess hair-care question {index}?",
            mentions=4 - index,
            latest_date="2026-12-12",
            example_urls=[f"https://source.example/post/{index}"],
        )
        for index in range(1, 4)
    ]

    paths = generate_content_drafts(groups, tmp_path, synthetic_mode=False)

    assert len(paths) == 3
    assert len(list((tmp_path / "content").glob("*.md"))) == 3
    for path in paths:
        draft = path.read_text(encoding="utf-8")
        validate_content_safety(draft)
        assert "https://source.example/post/" in draft
        assert "Content opportunity" in draft
        assert "no verified product catalog" in draft
        assert "Search intent" in draft
        assert "Target audience" in draft
        assert "Suggested title" in draft
        assert "Meta description" in draft
    with pytest.raises(ValueError, match="unsafe or unsupported"):
        validate_content_safety("This product will regrow hair.")
    validate_content_safety(
        "Original source title: "
        "[Onion juice and hair regrowth]"
        "(https://medicalsciences.stackexchange.com/questions/12702/example)"
    )
    synthetic_draft = build_draft(groups[0], synthetic_mode=True)
    assert "synthetic sample questions" in synthetic_draft
    assert "no source discussion URLs" in synthetic_draft
    rosemary_question = groups[0].model_copy(
        update={"question": "Can rosemary oil help with hair growth?"}
    )
    assert "anecdotes do not establish what will suit" in build_draft(
        rosemary_question,
        synthetic_mode=False,
    )


def test_insufficient_groups_preserve_existing_drafts(tmp_path):
    content_dir = tmp_path / "content"
    content_dir.mkdir()
    existing = content_dir / "draft-01.md"
    existing.write_text("Existing verified draft\n", encoding="utf-8")
    group = QuestionGroup(
        group_id="q1",
        question="What should I ask about hair shedding?",
        mentions=1,
        latest_date="2026-12-12",
        example_urls=["https://source.example/post/1"],
    )

    assert generate_content_drafts([group], tmp_path, synthetic_mode=False) == []
    assert existing.read_text(encoding="utf-8") == "Existing verified draft\n"


def test_empty_pipeline_run_preserves_existing_csv_outputs(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    questions_csv = output_dir / "questions.csv"
    visibility_csv = output_dir / "share_of_voice.csv"
    questions_csv.write_text("existing question data\n", encoding="utf-8")
    visibility_csv.write_text("existing visibility data\n", encoding="utf-8")
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        demo_mode=True,
        data_dir=tmp_path / "data",
        output_dir=output_dir,
    )

    PipelineRunner(config=config, store=DataStore(config)).run()

    assert questions_csv.read_text(encoding="utf-8") == "existing question data\n"
    assert visibility_csv.read_text(encoding="utf-8") == "existing visibility data\n"


def test_pipeline_cancellation_stops_after_ingestion_and_records_stage(tmp_path):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        demo_mode=True,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    runner = PipelineRunner(config=config, store=DataStore(config))
    runner.cancel()

    with pytest.raises(RuntimeError, match="cancelled"):
        runner.run()

    store = DataStore(config)
    persisted = store.get_all("pipeline_runs")[0]
    assert persisted["status"] == "failed"
    assert persisted["stage_statuses"][0]["stage"] == "ingestion"
    assert persisted["stage_statuses"][0]["status"] == "running"


def test_stackexchange_pipeline_processing_does_not_call_gemini(tmp_path):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        demo_mode=True,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    store.upsert_many(
        "sources",
        "source_id",
        [
            SourceDiscussion(
                source_id=f"stackexchange-medicalsciences-{index}",
                provider_id=str(index),
                source_url=f"https://medicalsciences.stackexchange.com/questions/{index}/hair",
                title=title,
                original_question=title,
                published_at=f"2024-01-0{index}T00:00:00+00:00",
                source_type="stackexchange",
                platform="Stack Exchange (medicalsciences)",
                provenance={"site": "medicalsciences"},
            ).model_dump(mode="json")
            for index, title in enumerate(
                (
                    "How can I choose a gentle shampoo for a dry scalp?",
                    "What should I ask about persistent hair shedding?",
                    "Does daily hair washing cause hair fall?",
                ),
                start=1,
            )
        ],
    )

    class NoCallGemini:
        configured = True
        model = "offline-guard"

        def generate_text(self, _prompt):
            raise AssertionError("Stack Exchange title extraction must not call Gemini.")

        def embed_texts(self, _texts):
            raise AssertionError("Stack Exchange grouping must not call Gemini.")

        def generate_content_response(self, _prompt):
            raise AssertionError("SOV is disabled for this pipeline run.")

    run = PipelineRunner(config=config, store=store, gemini=NoCallGemini()).run()

    assert run.questions_extracted == 3
    assert run.question_groups == 3
    assert run.content_drafts == 3
    current_groups = store.get_all("question_groups")
    assert all(
        group["scope_rule_version"] == SCOPE_RULE_VERSION
        for group in current_groups
    )


def test_api_health_reports_configuration(monkeypatch):
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    monkeypatch.setattr(settings, "source_provider", "stackexchange")
    monkeypatch.setattr(settings, "allow_metered_operations", False)
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["source_provider"] == "stackexchange"
    assert response.json()["metered_operations_enabled"] is False


def test_metered_api_routes_require_explicit_backend_opt_in(monkeypatch):
    monkeypatch.setattr(settings, "allow_metered_operations", False)

    class ForbiddenPipelineRunner:
        def __init__(self):
            raise AssertionError("A disabled route must not construct the pipeline runner.")

    monkeypatch.setattr(api_routes, "PipelineRunner", ForbiddenPipelineRunner)
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        ingestion = client.post("/ingestion")
        pipeline = client.post("/pipeline/run")

    assert ingestion.status_code == 503
    assert pipeline.status_code == 503
    assert "ALLOW_METERED_OPERATIONS=true" in pipeline.json()["detail"]


def test_api_allows_configured_react_origin(monkeypatch):
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    with TestClient(app) as client:
        response = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "authorization" in response.headers["access-control-allow-headers"].casefold()


def test_questions_api_includes_only_persisted_groundsocial_sources(monkeypatch):
    class FakeStore:
        def get_all(self, collection_name):
            records = {
                "sources": [
                    {
                        "source_id": "source-1",
                        "provider_id": "provider-1",
                        "source_type": "groundsocial",
                        "original_question": "Why is my hair shedding?",
                        "platform": "reddit",
                        "published_at": "2026-12-19",
                        "source_url": "https://source.example/post/1",
                        "provenance": {"topic": "hair fall"},
                    },
                    {
                        "source_id": "synthetic-1",
                        "source_type": "synthetic",
                        "source_url": "https://example.invalid/synthetic",
                    },
                ],
                "question_groups": [
                    {
                        "group_id": "group-1",
                        "question": "What can I do about hair shedding?",
                        "mentions": 1,
                        "latest_date": "2026-12-19",
                        "example_urls": ["https://source.example/post/1"],
                        "source_ids": ["source-1"],
                        "rank_score": 1.0,
                    },
                    {
                        "group_id": "synthetic-group",
                        "question": "Synthetic question?",
                        "mentions": 1,
                        "latest_date": "2026-12-19",
                        "source_ids": ["synthetic-1"],
                    },
                ],
            }
            return records.get(collection_name, [])

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/questions")

    assert response.status_code == 200
    groups = response.json()["groups"]
    assert len(groups) == 1
    assert groups[0]["sources"] == [
        {
            "source_id": "source-1",
            "provider_id": "provider-1",
            "question": "Why is my hair shedding?",
            "platform": "reddit",
            "published_at": "2026-12-19",
            "source_url": "https://source.example/post/1",
            "provenance": {"topic": "hair fall"},
        }
    ]


def test_csv_export_endpoints_use_persisted_verified_data(monkeypatch):
    class FakeStore:
        def get_all(self, collection_name):
            if collection_name == "sources":
                return [
                    {"source_id": "real-1", "source_type": "stackexchange"},
                    {"source_id": "synthetic-1", "source_type": "synthetic"},
                ]
            if collection_name == "question_groups":
                return [
                    {
                        "group_id": "real-group",
                        "question": "What should I ask about hair shedding?",
                        "mentions": 2,
                        "latest_date": "2026-12-19",
                        "example_urls": ["https://health.example/questions/1"],
                        "source_ids": ["real-1"],
                        "scope_rule_version": SCOPE_RULE_VERSION,
                    },
                    {
                        "group_id": "stale-version-group",
                        "question": "Previously included duplicate-source group?",
                        "mentions": 99,
                        "latest_date": "2026-12-19",
                        "example_urls": ["https://health.example/questions/1"],
                        "source_ids": ["real-1"],
                        "scope_rule_version": "stackexchange-haircare-v6",
                    },
                    {
                        "group_id": "stale-stackexchange-group",
                        "question": "Previously included out-of-scope question?",
                        "mentions": 99,
                        "latest_date": "2026-12-19",
                        "example_urls": ["https://health.example/questions/1"],
                        "source_ids": ["real-1"],
                    },
                    {
                        "group_id": "synthetic-group",
                        "question": "Synthetic question?",
                        "mentions": 1,
                        "latest_date": "2026-12-19",
                        "source_ids": ["synthetic-1"],
                    },
                ]
            if collection_name == "share_of_voice":
                return [
                    {
                        "row_id": "run-1|Pilgrim",
                        "run_date": "2026-12-20",
                        "model": "gemini-test",
                        "brand": "Pilgrim",
                        "answers_mentioning": 1,
                        "total_questions": 8,
                        "question_set_version": "hair-buyer-questions-v1",
                        "run_id": "run-1",
                    }
                ]
            return []

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        questions = client.get("/exports/questions.csv")
        visibility = client.get("/exports/share-of-voice.csv")

    assert questions.status_code == visibility.status_code == 200
    question_reader = csv.DictReader(questions.text.splitlines())
    assert tuple(question_reader.fieldnames or ()) == QUESTION_COLUMNS
    question_rows = list(question_reader)
    assert len(question_rows) == 1
    assert question_rows[0]["group_id"] == "real-group"
    assert "synthetic-group" not in questions.text
    assert "stale-stackexchange-group" not in questions.text
    assert "stale-version-group" not in questions.text
    visibility_reader = csv.DictReader(visibility.text.splitlines())
    assert tuple(visibility_reader.fieldnames or ()) == (
        "run_date",
        "model",
        "brand",
        "answers_mentioning",
        "total_questions",
    )
    assert next(visibility_reader)["brand"] == "Pilgrim"


def test_content_api_hides_drafts_not_grounded_in_current_source_groups(monkeypatch, tmp_path):
    content_dir = tmp_path / "content"
    content_dir.mkdir()
    (content_dir / "draft-01.md").write_text(
        "# Shampoo mystery water\n\n"
        "Original Stack Exchange title: "
        "[What's in my shampoo mystery water?]"
        "(https://medicalsciences.stackexchange.com/questions/184036/whats-in-my-shampoo-mystery-water)\n",
        encoding="utf-8",
    )
    (content_dir / "draft-02.md").write_text(
        "# Unsupported question?\n\n"
        "Original Stack Exchange title: "
        "[Unsupported question?]"
        "(https://medicalsciences.stackexchange.com/questions/184036/whats-in-my-shampoo-mystery-water)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "output_dir", tmp_path)

    class FakeStore:
        def get_all(self, collection_name):
            records = {
                "sources": [
                    {
                        "source_id": "source-medicalsciences-1",
                        "source_type": "stackexchange",
                        "source_url": "https://medicalsciences.stackexchange.com/questions/184036/whats-in-my-shampoo-mystery-water",
                        "original_question": "What&#39;s in my shampoo mystery water?",
                        "provenance": {"site": "medicalsciences"},
                    },
                    {
                        "source_id": "source-health-alias-1",
                        "source_type": "stackexchange",
                        "source_url": "https://medicalsciences.stackexchange.com/questions/184036/whats-in-my-shampoo-mystery-water",
                        "original_question": "What&#39;s in my shampoo mystery water?",
                        "provenance": {"site": "health"},
                    },
                ],
                "question_groups": [
                    {
                        "question": "What's in my shampoo mystery water?",
                        "source_ids": ["source-medicalsciences-1"],
                        "scope_rule_version": SCOPE_RULE_VERSION,
                    }
                ],
            }
            return records.get(collection_name, [])

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/content")

    assert response.status_code == 200
    drafts = response.json()["drafts"]
    assert [draft["file"] for draft in drafts] == ["draft-01.md"]
    assert drafts[0]["sources"] == [
        "https://medicalsciences.stackexchange.com/questions/184036/whats-in-my-shampoo-mystery-water"
    ]


def test_questions_api_exposes_collection_summary_and_exclusion_provenance(monkeypatch):
    sources = [
        {
            "source_id": f"stackexchange-source-{index}",
            "source_type": "stackexchange",
            "provider_id": str(index),
            "original_question": f"Question {index}",
            "source_url": f"https://example.test/questions/{index}",
            "platform": "Stack Exchange",
            "published_at": "2026-01-01T00:00:00+00:00",
            "provenance": {"site": "medicalsciences"},
        }
        for index in range(20)
    ]
    groups = [
        {
            "group_id": f"group-{index}",
            "question": f"Selected question {index}",
            "mentions": 1,
            "latest_date": "2026-01-01",
            "source_ids": [f"stackexchange-source-{index}"],
            "scope_rule_version": SCOPE_RULE_VERSION,
        }
        for index in range(3)
    ]
    exclusions = [
        {
            "exclusion_id": f"stackexchange-source-{index}",
            "source_id": f"stackexchange-source-{index}",
            "provider_id": str(index),
            "original_title": f"Excluded question {index}",
            "source_url": f"https://example.test/questions/{index}",
            "site": "medicalsciences",
            "published_at": "2026-01-01T00:00:00+00:00",
            "reason": "Outside the hair-care scope.",
            "rule_version": "stackexchange-haircare-v1",
        }
        for index in range(3, 20)
    ]

    class FakeStore:
        def get_all(self, collection_name):
            records = {
                "sources": sources,
                "question_groups": groups,
                "question_exclusions": exclusions,
            }
            return records.get(collection_name, [])

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/questions")

    assert response.status_code == 200
    payload = response.json()
    assert payload["source_record_count"] == 20
    assert payload["selected_group_count"] == 3
    assert payload["excluded_record_count"] == 17
    assert len(payload["exclusions"]) == 17
    assert payload["exclusions"][0]["original_title"] == "Excluded question 3"
    assert payload["exclusions"][0]["source_url"] == "https://example.test/questions/3"
    assert payload["exclusions"][0]["reason"] == "Outside the hair-care scope."


def test_ingestion_api_returns_groundsocial_provenance(monkeypatch):
    monkeypatch.setattr(settings, "allow_metered_operations", True)

    class FakePipelineRunner:
        def ingest_sources(self):
            return {
                "source_mode": "groundsocial",
                "provider": "groundsocial",
                "endpoint": "https://api.groundsocial.dev/v1/prism/audience-questions",
                "sources_seen": 2,
                "sources_added": 2,
                "events_recorded": 1,
                "warnings": [],
            }

    monkeypatch.setattr(api_routes, "PipelineRunner", FakePipelineRunner)
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.post("/ingestion")

    assert response.status_code == 200
    assert response.json()["provider"] == "groundsocial"
    assert response.json()["sources_added"] == 2
    assert response.json()["events_recorded"] == 1


def test_manual_pipeline_endpoint_returns_execution_status(monkeypatch):
    monkeypatch.setattr(settings, "allow_metered_operations", True)

    class FakePipelineRunner:
        def run(self):
            return PipelineRun(
                run_id="run-test",
                started_at="2026-12-20T00:00:00+00:00",
                finished_at="2026-12-20T00:00:01+00:00",
                status="partial",
                source_mode="groundsocial",
                warnings=["Groundsocial quota exhausted."],
            )

    monkeypatch.setattr(api_routes, "PipelineRunner", FakePipelineRunner)
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.post("/pipeline/run")

    assert response.status_code == 200
    assert response.json()["run_id"] == "run-test"
    assert response.json()["status"] == "partial"
    assert response.json()["warnings"] == ["Groundsocial quota exhausted."]


def test_dashboard_exposes_groundsocial_query_provenance(monkeypatch):
    monkeypatch.setattr(settings, "source_provider", "groundsocial")
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    monkeypatch.setattr(settings, "scheduler_owner", "apscheduler")
    historical_runs = [
        PipelineRun(
            run_id="partial-run",
            started_at="2026-12-18T00:00:00+00:00",
            finished_at="2026-12-18T00:01:00+00:00",
            status="partial",
            source_mode="stackexchange",
        ).model_dump(mode="json"),
        PipelineRun(
            run_id="completed-run",
            started_at="2026-12-19T00:00:00+00:00",
            finished_at="2026-12-19T00:01:00+00:00",
            status="completed",
            source_mode="stackexchange",
        ).model_dump(mode="json"),
    ]

    class FakeStore:
        def get_all(self, collection_name):
            records = {
                "sources": [
                    {
                        "source_id": "groundsocial-source-1",
                        "provider_id": "provider-source-1",
                        "source_type": "groundsocial",
                        "platform": "reddit",
                        "original_question": "What should I ask about hair fall?",
                        "source_url": "https://source.example/post/1",
                        "published_at": "2026-12-19T00:00:00Z",
                        "provenance": {
                            "topic": "hair fall and hair growth",
                            "request_id": "request-1",
                            "response_received_at": "2026-12-20T00:00:00Z",
                        },
                    },
                    {
                        "source_id": "legacy-synthetic",
                        "source_type": "synthetic",
                        "platform": "unknown",
                    },
                ],
                "question_groups": [
                    {
                        "group_id": "groundsocial-group",
                        "source_ids": ["groundsocial-source-1"],
                    },
                    {"group_id": "legacy-group", "source_ids": ["legacy-synthetic"]},
                ],
                "share_of_voice": [],
                "pipeline_runs": historical_runs,
                "ingestion_events": [
                    {
                        "event_id": "event-1",
                        "provider": "groundsocial",
                        "endpoint": "https://api.groundsocial.dev/v1/prism/audience-questions",
                        "topic": "hair fall",
                        "fetched_at": "2026-12-20T00:00:00+00:00",
                        "status_code": 200,
                        "result_count": 1,
                    },
                    {
                        "event_id": "event-2",
                        "provider": "stackexchange",
                        "endpoint": "https://api.stackexchange.com/2.3/search",
                        "fetched_at": "2026-12-21T00:00:00+00:00",
                        "status_code": 429,
                        "error_code": "quota_exhausted",
                        "metadata": {"quota_remaining": 0},
                    },
                ],
            }
            return records.get(collection_name, [])

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/dashboard")

    payload = response.json()
    assert response.status_code == 200
    assert payload["source_count"] == 1
    assert payload["question_group_count"] == 1
    assert payload["source_provenance"]["provider"] == "groundsocial"
    assert payload["source_provenance"]["recent_queries"][0]["status_code"] == 429
    assert payload["source_provenance"]["platform_counts"] == {"reddit": 1}
    recent_source = payload["source_provenance"]["recent_sources"][0]
    assert recent_source["source_id"] == "groundsocial-source-1"
    assert recent_source["provider_id"] == "provider-source-1"
    assert recent_source["question"] == "What should I ask about hair fall?"
    assert recent_source["request_id"] == "request-1"
    assert payload["source_health"]["provider"] == "groundsocial"
    assert payload["source_health"]["event_count"] == 1
    assert payload["source_health"]["successful_event_count"] == 1
    assert payload["source_health"]["failed_event_count"] == 0
    assert payload["source_health"]["providers"]["stackexchange"] == {
        "event_count": 1,
        "successful_event_count": 0,
        "failed_event_count": 1,
        "last_fetched_at": "2026-12-21T00:00:00+00:00",
        "last_status_code": 429,
        "last_error_code": "quota_exhausted",
        "quota_remaining": 0,
    }
    assert payload["scheduler_health"] == {
        "owner": "apscheduler",
        "status": "disabled",
        "runtime_enabled": False,
        "last_run_status": "completed",
        "last_run_at": "2026-12-19T00:01:00+00:00",
        "last_successful_run_at": "2026-12-19T00:01:00+00:00",
        "last_successful_run_id": "completed-run",
    }


def test_dashboard_reports_external_scheduler_owner_without_claiming_runtime_enabled(
    monkeypatch,
):
    monkeypatch.setattr(settings, "scheduler_owner", "render_cron")
    monkeypatch.setattr(settings, "scheduler_enabled", True)
    monkeypatch.setattr(settings, "allow_metered_operations", True)

    class EmptyStore:
        def get_all(self, _collection_name):
            return []

    monkeypatch.setattr(api_routes, "get_store", lambda: EmptyStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/dashboard")

    assert response.status_code == 200
    assert response.json()["scheduler_health"] == {
        "owner": "render_cron",
        "status": "external_owner",
        "runtime_enabled": False,
        "last_run_status": None,
        "last_run_at": None,
        "last_successful_run_at": None,
        "last_successful_run_id": None,
    }


def test_dashboard_data_mode_uses_persisted_sources_and_labels_historical_run(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "source_provider", "groundsocial")
    monkeypatch.setattr(settings, "output_dir", tmp_path)
    historical_run = PipelineRun(
        run_id="historical-groundsocial-run",
        started_at="2025-01-01T00:00:00+00:00",
        finished_at="2025-01-01T00:01:00+00:00",
        status="partial",
        source_mode="groundsocial",
        warnings=["Groundsocial quota exhausted."],
    ).model_dump(mode="json")
    sources = [
        {
            "source_id": f"stackexchange-source-{index}",
            "source_type": "stackexchange",
            "platform": "Stack Exchange (medicalsciences)",
            "original_question": f"Hair-loss question {index}",
            "source_url": f"https://medicalsciences.stackexchange.com/questions/{index}",
            "published_at": "2024-12-01T00:00:00Z",
            "provenance": {},
        }
        for index in range(20)
    ]

    class FakeStore:
        def get_all(self, collection_name):
            records = {
                "sources": sources,
                "question_groups": [],
                "share_of_voice": [],
                "pipeline_runs": [historical_run],
                "visibility_runs": [],
                "ingestion_events": [],
            }
            return records.get(collection_name, [])

    monkeypatch.setattr(api_routes, "get_store", lambda: FakeStore())
    with TestClient(app, headers=_AUTH_HEADERS) as client:
        response = client.get("/dashboard")

    payload = response.json()
    assert response.status_code == 200
    assert payload["source_count"] == 20
    assert payload["data_mode"] == "Stack Exchange"
    assert payload["latest_run"]["run_id"] == "historical-groundsocial-run"
    assert payload["latest_run"]["source_mode"] == "groundsocial"
    assert payload["latest_run"]["status"] == "partial"
    assert payload["latest_run"]["display_label"] == "Historical partial Groundsocial run"
    assert payload["pipeline_runs"][0]["run_id"] == "historical-groundsocial-run"


def test_repeated_pipeline_runs_do_not_duplicate_sources_or_questions(tmp_path):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
        groundsocial_api_key="test-key",
        scheduler_enabled=False,
    )
    store = DataStore(config)
    now = datetime.now(timezone.utc).isoformat()

    class FakeGroundsocialClient:
        endpoint = "https://api.groundsocial.dev/v1/prism/audience-questions"

        def fetch_topics(self):
            from backend.app.services.groundsocial_client import GroundsocialFetchResult

            return GroundsocialFetchResult(
                discussions=[
                    SourceDiscussion(
                        source_id=f"groundsocial-test-{index}",
                        source_url=f"https://source.example/post/{index}",
                        title=title,
                        text="I want practical, cautious information.",
                        original_question=title,
                        platform="reddit",
                        published_at=now,
                        source_type="groundsocial",
                        provenance={
                            "provider": "groundsocial",
                            "endpoint": self.endpoint,
                            "topic": "hair fall",
                            "topics": ["hair fall"],
                            "fetched_at": now,
                        },
                    )
                    for index, title in enumerate(
                        (
                            "Why is my hair falling out?",
                            "How should I choose a shampoo?",
                            "Can I simplify my hair-care routine?",
                            "What should I ask a professional about shedding?",
                        ),
                        start=1,
                    )
                ],
                events=[
                    {
                        "event_id": "event-test",
                        "provider": "groundsocial",
                        "endpoint": self.endpoint,
                        "topic": "hair fall",
                        "fetched_at": now,
                        "status_code": 200,
                        "result_count": 4,
                        "error_code": None,
                        "metadata": {},
                    }
                ],
            )

    runner = PipelineRunner(config=config, store=store, groundsocial_client=FakeGroundsocialClient())
    first = runner.run()
    second = runner.run()

    assert first.sources_added == 4
    assert second.sources_added == 0
    assert second.questions_extracted == 0
    assert len(store.get_all("sources")) == 4
    assert len(store.get_all("question_mentions")) == 4
    assert store.get_all("ingestion_events")[0]["provider"] == "groundsocial"
    assert len(store.get_all("pipeline_runs")) == 2
    assert first.content_drafts == second.content_drafts == 3


def test_same_day_visibility_runs_are_persisted_without_overwrite(tmp_path):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        demo_mode=True,
        allow_metered_operations=True,
        allow_sov_evaluation=True,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)

    class FakeGemini:
        configured = True
        model = "gemini-test"

        def generate_content_response(self, prompt):
            return SimpleNamespace(
                text="A neutral answer without brand recommendations.",
                candidates=[
                    SimpleNamespace(
                        finish_reason="STOP",
                        grounding_metadata=None,
                        citation_metadata=None,
                    )
                ],
                prompt_feedback=None,
                usage_metadata=None,
            )

        def embed_texts(self, texts):
            return []

    class NoRequestSource:
        endpoint = "https://api.stackexchange.com/2.3/search"

        def fetch_topics(self, *args, **kwargs):
            raise AssertionError("Demo mode must skip the source request.")

    runner = PipelineRunner(
        config=config,
        store=store,
        source_client=NoRequestSource(),
        gemini=FakeGemini(),
    )
    first = runner.run()
    second = runner.run()

    rows = store.get_all("share_of_voice")
    responses = store.get_all("visibility_responses")
    assert first.status == second.status == "partial"
    assert len(rows) == 12
    assert len({row["row_id"] for row in rows}) == 12
    assert len(responses) == 16


def test_incremental_stackexchange_ingestion_deduplicates_and_appends_new_stable_ids(
    tmp_path,
):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)

    def source(source_id: str, question_id: str) -> SourceDiscussion:
        return SourceDiscussion(
            source_id=source_id,
            provider_id=question_id,
            source_url=f"https://example.test/questions/{question_id}",
            title=f"Question {question_id}",
            original_question=f"Question {question_id}",
            platform="Stack Exchange (medicalsciences)",
            published_at="2026-01-01T00:00:00+00:00",
            source_type="stackexchange",
            provenance={"site": "medicalsciences"},
        )

    class FakeStackExchangeClient:
        endpoint = "https://api.stackexchange.com/2.3/search"

        def __init__(self):
            self.batches = [
                [source("stackexchange-medicalsciences-42", "42")],
                [source("stackexchange-medicalsciences-42", "42")],
                [
                    source("stackexchange-medicalsciences-42", "42"),
                    source("stackexchange-medicalsciences-43", "43"),
                ],
            ]

        def fetch_topics(self, *args, **kwargs):
            return SourceFetchResult(discussions=self.batches.pop(0))

    client = FakeStackExchangeClient()
    runner = PipelineRunner(config=config, store=store, source_client=client)

    first = runner.ingest_sources()
    repeated = runner.ingest_sources()
    appended = runner.ingest_sources()

    assert first["sources_added"] == 1
    assert repeated["sources_added"] == 0
    assert appended["sources_added"] == 1
    persisted = store.get_all("sources")
    assert len(persisted) == 2
    assert {record["source_id"] for record in persisted} == {
        "stackexchange-medicalsciences-42",
        "stackexchange-medicalsciences-43",
    }


def test_force_full_stackexchange_ingestion_uses_all_sites_without_fromdate(tmp_path):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        stackexchange_site="medicalsciences",
        stackexchange_sites="medicalsciences,biology",
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)

    class FakeStackExchangeClient:
        endpoint = "https://api.stackexchange.com/2.3/search"

        def __init__(self):
            self.calls = []

        def fetch_topics_for_sites(self, *args, **kwargs):
            self.calls.append(kwargs)
            return SourceFetchResult()

    client = FakeStackExchangeClient()
    runner = PipelineRunner(config=config, store=store, source_client=client)

    runner.ingest_sources(force_full=True)

    assert client.calls == [{
        "fromdate": None,
        "sites": ("medicalsciences", "biology"),
    }]


def test_groundsocial_is_disabled_and_cannot_be_selected(tmp_path):
    config = Settings(
        _env_file=None,
        groundsocial_api_key=None,
        source_provider="groundsocial",
        gemini_api_key=None,
        demo_mode=False,
        scheduler_enabled=False,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)

    with pytest.raises(RuntimeError, match="Groundsocial is disabled"):
        PipelineRunner(config=config, store=store)

    assert store.get_all("sources") == []
    assert store.get_all("question_mentions") == []
    assert not list((tmp_path / "output" / "content").glob("*.md"))


def test_pipeline_persists_safe_error_instead_of_exception_text(tmp_path, monkeypatch):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    runner = PipelineRunner(config=config, store=store)

    def fail_ingestion():
        raise RuntimeError("provider-token-must-not-be-persisted")

    monkeypatch.setattr(runner, "ingest_sources", fail_ingestion)
    with pytest.raises(RuntimeError):
        runner.run()

    [stored_run] = store.get_all("pipeline_runs")
    assert stored_run["status"] == "failed"
    assert "provider-token-must-not-be-persisted" not in stored_run["error"]
    assert stored_run["error"].startswith("Pipeline failed.")
