import json
import os
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from backend.app.config import Settings
from backend.app.services.groundsocial_client import (
    GROUNDSOCIAL_ENDPOINT,
    HAIR_TOPICS,
    GroundsocialClient,
    GroundsocialQuotaError,
    GroundsocialRawResponse,
    normalize_audience_questions,
)


class FakeResponse:
    def __init__(self, status_code, payload, headers=None, text=None):
        self.status_code = status_code
        self.payload = payload
        self.headers = headers or {}
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        return self.payload


def test_normalizes_questions_and_source_metadata_without_fabricating_urls():
    payload = {
        "data": {
            "questions": [
                {
                    "question": "  Why does my hair thin?  ",
                    "sources": [
                        {
                            "id": "post-1",
                            "platform": "reddit",
                            "url": "https://reddit.com/r/hair/comments/post-1",
                            "published_at": "2026-12-01T10:00:00Z",
                            "title": "Original discussion title",
                            "text": "Discussion excerpt",
                        },
                        {
                            "id": "video-2",
                            "platform": "youtube",
                            "published_at": "2026-12-02T10:00:00Z",
                        },
                    ],
                }
            ]
        }
    }

    sources = normalize_audience_questions(
        payload,
        topic="hair thinning",
        fetched_at="2026-12-20T00:00:00+00:00",
    )

    assert len(sources) == 2
    reddit = next(source for source in sources if source.platform == "reddit")
    youtube = next(source for source in sources if source.platform == "youtube")
    assert reddit.original_question == "  Why does my hair thin?  "
    assert reddit.provider_id == "post-1"
    assert reddit.source_url == "https://reddit.com/r/hair/comments/post-1"
    assert reddit.published_at == "2026-12-01T10:00:00Z"
    assert reddit.title == "Original discussion title"
    assert reddit.text == "Discussion excerpt"
    assert reddit.provenance["provider"] == "groundsocial"
    assert reddit.provenance["endpoint"] == GROUNDSOCIAL_ENDPOINT
    assert reddit.provenance["topic"] == "hair thinning"
    assert youtube.source_url == ""
    assert not youtube.source_url


def test_normalization_uses_url_for_deduplication_and_does_not_invent_urls():
    payload = {
        "questions": [
            {
                "question": "What helps with hair fall?",
                "sources": [
                    {"id": "alternate-id", "platform": "reddit", "url": "https://example.com/post"},
                    {"platform": "reddit", "url": "https://example.com/post"},
                    {"platform": "forum"},
                ],
            }
        ]
    }

    sources = normalize_audience_questions(payload, topic="hair fall")

    assert len(sources) == 2
    with_url = next(source for source in sources if source.source_url)
    without_url = next(source for source in sources if source.platform == "forum")
    assert with_url.source_id == normalize_audience_questions(
        payload, topic="another topic"
    )[0].source_id
    assert without_url.source_url == ""
    assert without_url.source_id.startswith("groundsocial-")


def test_client_sends_bearer_auth_topic_and_timeout_and_records_provenance():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=1)
    session = Mock()
    session.get.return_value = FakeResponse(
        200,
        {
            "questions": [
                {
                    "question": "How do I care for thinning hair?",
                    "platform": "reddit",
                    "source_url": "https://reddit.com/r/hair/comments/example",
                }
            ],
            "request_id": "request-1",
            "credits_used": 30,
        },
    )
    client = GroundsocialClient(config=config, session=session)

    result = client.fetch_topics(("hair thinning",))

    assert len(result.discussions) == 1
    assert result.events[0]["provider"] == "groundsocial"
    assert result.events[0]["endpoint"] == GROUNDSOCIAL_ENDPOINT
    assert result.events[0]["status_code"] == 200
    assert result.events[0]["result_count"] == 1
    session.get.assert_called_once()
    call = session.get.call_args.kwargs
    assert call["params"] == {"topic": "hair thinning"}
    assert call["headers"] == {"Authorization": "Bearer test-key"}
    assert call["timeout"] == config.request_timeout_seconds


def test_raw_single_topic_request_preserves_body_and_never_retries():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=3)
    raw_body = '{"questions":[],"request_id":"request-1"}'
    response = FakeResponse(
        200,
        {},
        headers={"Content-Type": "application/json", "X-Request-ID": "request-1"},
        text=raw_body,
    )
    session = Mock()
    session.get.return_value = response
    client = GroundsocialClient(config=config, session=session)

    result = client.fetch_topic_raw_once("hair fall and hair growth")

    assert result.body == raw_body
    assert result.status_code == 200
    assert result.endpoint == GROUNDSOCIAL_ENDPOINT
    assert result.response_headers["x-request-id"] == "request-1"
    session.get.assert_called_once()


def test_raw_single_topic_request_stops_on_quota_error_without_retry():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=3)
    session = Mock()
    error_body = '{"error":{"code":"spend_cap_reached"}}'
    session.get.return_value = FakeResponse(402, {}, text=error_body)
    client = GroundsocialClient(config=config, session=session)

    with pytest.raises(GroundsocialQuotaError) as error:
        client.fetch_topic_raw_once("hair fall and hair growth")

    assert error.value.status_code == 402
    assert error.value.response_body == error_body
    session.get.assert_called_once()


def test_quota_exhaustion_stops_remaining_topic_calls_without_synthetic_data():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=2)
    session = Mock()
    session.get.return_value = FakeResponse(402, {"error": {"code": "quota_exhausted"}})
    client = GroundsocialClient(config=config, session=session)

    result = client.fetch_topics(HAIR_TOPICS)

    assert result.discussions == []
    assert len(result.events) == 1
    assert result.events[0]["status_code"] == 402
    assert "quota" in result.warnings[0].lower()
    session.get.assert_called_once()


def test_service_unavailable_retries_and_404_is_recorded_as_no_results():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=2)
    session = Mock()
    session.get.side_effect = [
        FakeResponse(503, {}, headers={"Retry-After": "0"}),
        FakeResponse(404, {"error": {"code": "not_found"}}),
    ]
    client = GroundsocialClient(config=config, session=session)

    result = client.fetch_topics(("hair fall",))

    assert result.discussions == []
    assert result.events[0]["status_code"] == 404
    assert result.events[0]["result_count"] == 0
    assert not result.warnings
    assert session.get.call_count == 2


def test_same_source_returned_by_multiple_topics_is_deduplicated_with_provenance():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=1)
    session = Mock()
    session.get.return_value = FakeResponse(
        200,
        {
            "questions": [
                {
                    "question": "What helps with hair fall?",
                    "platform": "reddit",
                    "source_url": "https://reddit.com/r/hair/comments/shared",
                }
            ]
        },
    )
    client = GroundsocialClient(config=config, session=session)

    result = client.fetch_topics(("hair fall", "hair growth"))

    assert len(result.discussions) == 1
    assert result.discussions[0].provenance["topics"] == ["hair fall", "hair growth"]
    assert len(result.events) == 2
    assert session.get.call_count == 2


def test_default_fetch_covers_all_five_configured_hair_topics():
    config = Settings(_env_file=None, groundsocial_api_key="test-key", retry_attempts=1)
    session = Mock()
    session.get.side_effect = [
        FakeResponse(
            200,
            {
                "questions": [
                    {
                        "question": f"How do I learn about {topic}?",
                        "platform": "reddit",
                        "source_url": f"https://reddit.com/r/hair/comments/{index}",
                    }
                ]
            },
        )
        for index, topic in enumerate(HAIR_TOPICS, start=1)
    ]

    result = GroundsocialClient(config=config, session=session).fetch_topics()

    assert len(result.discussions) == 5
    assert {call.kwargs["params"]["topic"] for call in session.get.call_args_list} == set(HAIR_TOPICS)
    assert len(result.events) == 5


@pytest.mark.integration
def test_groundsocial_live_integration_when_credentials_are_configured():
    config = Settings()
    if not config.groundsocial_api_key:
        pytest.skip("GROUNDSOCIAL_API_KEY is not configured.")

    client = GroundsocialClient(config=config)
    try:
        result = client.fetch_topic(
            "hair fall and hair growth, rosemary oil, hair care routines, hair thinning"
        )
    except GroundsocialQuotaError:
        pytest.skip("Groundsocial account has no remaining API credits.")

    assert result, "The authenticated Groundsocial request returned no normalized source questions."
    assert all(source.source_type == "groundsocial" for source in result)
    assert all(source.original_question.strip() for source in result)
    assert any(source.source_url for source in result), (
        "Groundsocial returned questions but none included a source URL."
    )
    print(
        f"Groundsocial live integration retrieved {len(result)} real audience-question sources."
    )


def test_controlled_recovery_persists_raw_response_before_processing(tmp_path):
    import json

    from backend.app.database import DataStore
    from backend.app.services import recovery
    from backend.app.services.groundsocial_client import GroundsocialRawResponse

    config = Settings(
        _env_file=None,
        groundsocial_api_key="test-key",
        gemini_api_key=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )

    class AtlasReadyTestStore(DataStore):
        def ping(self):
            return None

    payload = {
        "request_id": "request-test",
        "credits_used": 17,
        "credits_remaining": 83,
        "questions": [
            {
                "question": "What should I know before trying rosemary oil?",
                "sources": [
                    {
                        "id": "provider-1",
                        "platform": "reddit",
                        "url": "https://source.example/one",
                        "published_at": "2026-12-10T00:00:00Z",
                    }
                ],
            },
            {
                "question": "How can I choose a gentle hair care routine?",
                "sources": [
                    {
                        "id": "provider-2",
                        "platform": "forum",
                        "url": "https://source.example/two",
                        "published_at": "2026-12-11T00:00:00Z",
                    }
                ],
            },
            {
                "question": "What should I ask about ongoing hair fall?",
                "sources": [
                    {
                        "id": "provider-3",
                        "platform": "reddit",
                        "url": "https://source.example/three",
                        "published_at": "2026-12-12T00:00:00Z",
                    }
                ],
            },
        ],
    }
    response_body = json.dumps(payload)

    class OneShotClient:
        endpoint = GROUNDSOCIAL_ENDPOINT

        def __init__(self):
            self.calls = 0

        def fetch_topic_raw_once(self, topic):
            self.calls += 1
            assert topic == "hair fall and hair growth"
            return GroundsocialRawResponse(
                topic=topic,
                endpoint=self.endpoint,
                requested_at="2026-12-20T00:00:00+00:00",
                received_at="2026-12-20T00:00:01+00:00",
                status_code=200,
                body=response_body,
                response_headers={"x-request-id": "request-test"},
            )

    store = AtlasReadyTestStore(config)
    client = OneShotClient()
    original_normalizer = recovery.normalize_audience_questions

    def assert_raw_persisted_before_normalizing(*args, **kwargs):
        saved = store.get_all("groundsocial_raw_responses")
        assert saved and saved[0]["raw_response_text"] == response_body
        return original_normalizer(*args, **kwargs)

    recovery.normalize_audience_questions = assert_raw_persisted_before_normalizing
    try:
        result = recovery.run_controlled_recovery(config, store, client)
    finally:
        recovery.normalize_audience_questions = original_normalizer

    assert client.calls == 1
    assert result["api_status"] == 200
    assert result["credits_used"] == 17
    assert result["records_persisted"] == 3
    assert result["question_groups"] == 3
    assert result["drafts_generated"] == 3
    sources = store.get_all("sources")
    assert {source["provider_id"] for source in sources} == {
        "provider-1",
        "provider-2",
        "provider-3",
    }
    assert all(source["provenance"]["request_id"] == "request-test" for source in sources)
    assert len(list((tmp_path / "output" / "content").glob("*.md"))) == 3
