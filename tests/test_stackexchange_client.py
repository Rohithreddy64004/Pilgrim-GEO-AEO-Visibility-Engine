from unittest.mock import Mock

from backend.app.config import Settings
from backend.app.services.stackexchange_client import (
    STACKEXCHANGE_ENDPOINT,
    StackExchangeClient,
)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload


def test_search_results_preserve_public_question_provenance_and_deduplicate():
    config = Settings(_env_file=None, source_provider="stackexchange", stackexchange_site="health")
    item = {
        "question_id": 42,
        "title": "Why is my hair thinning?",
        "link": "https://health.stackexchange.com/questions/42/example",
        "creation_date": 1797465600,
        "content_license": "CC BY-SA 4.0",
        "owner": {
            "display_name": "Community Member",
            "link": "https://health.stackexchange.com/users/7/member",
        },
    }
    session = Mock()
    session.get.side_effect = [
        FakeResponse(200, {"items": [item], "has_more": False, "quota_remaining": 9999}),
        FakeResponse(200, {"items": [item], "has_more": False, "quota_remaining": 9998}),
    ]
    client = StackExchangeClient(config=config, session=session, sleep=Mock())

    result = client.fetch_topics(("hair thinning", "hair fall"), fromdate=1797000000)

    assert len(result.discussions) == 1
    source = result.discussions[0]
    assert source.source_id == "stackexchange-health-42"
    assert source.provider_id == "42"
    assert source.original_question == item["title"]
    assert source.source_url == item["link"]
    assert source.platform == "Stack Exchange (health)"
    assert source.published_at == "2026-12-17T00:00:00+00:00"
    assert source.provenance["author_name"] == "Community Member"
    assert source.provenance["author_url"] == item["owner"]["link"]
    assert source.provenance["license_name"] == "CC BY-SA 4.0"
    assert source.provenance["license_url"] == "https://creativecommons.org/licenses/by-sa/4.0/"
    assert result.events[0]["metadata"]["quota_remaining"] == 9999
    assert session.get.call_count == 2
    assert session.get.call_args_list[0].args[0] == STACKEXCHANGE_ENDPOINT
    assert session.get.call_args_list[0].kwargs["params"]["fromdate"] == 1797000000
    assert session.get.call_args_list[0].kwargs["params"]["pagesize"] == 50


def test_search_result_titles_decode_html_entities_without_changing_wording():
    config = Settings(_env_file=None, source_provider="stackexchange", stackexchange_site="health")
    session = Mock()
    session.get.return_value = FakeResponse(
        200,
        {
            "items": [{
                "question_id": 45,
                "title": "What&#39;s in my shampoo?",
                "link": "https://health.stackexchange.com/questions/45/example",
                "creation_date": 1797465600,
            }],
            "has_more": False,
        },
    )

    [source] = StackExchangeClient(config=config, session=session, sleep=Mock()).fetch_topics(
        ("shampoo",)
    ).discussions

    assert source.title == "What's in my shampoo?"
    assert source.original_question == "What's in my shampoo?"


def test_multi_site_fetch_preserves_stable_site_specific_ids():
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        stackexchange_site="medicalsciences",
        stackexchange_sites="medicalsciences,biology",
    )
    session = Mock()
    session.get.side_effect = [
        FakeResponse(
            200,
            {
                "items": [{
                    "question_id": 42,
                    "title": "How to monitor hair loss?",
                    "link": "https://medicalsciences.stackexchange.com/questions/42/example",
                    "creation_date": 1797465600,
                }],
                "has_more": False,
            },
        ),
        FakeResponse(
            200,
            {
                "items": [{
                    "question_id": 42,
                    "title": "How does the hair growth cycle work?",
                    "link": "https://biology.stackexchange.com/questions/42/example",
                    "creation_date": 1797465600,
                }],
                "has_more": False,
            },
        ),
    ]
    client = StackExchangeClient(config=config, session=session, sleep=Mock())

    result = client.fetch_topics_for_sites(
        ("hair care",),
        sites=config.stackexchange_site_list,
    )

    assert {source.source_id for source in result.discussions} == {
        "stackexchange-medicalsciences-42",
        "stackexchange-biology-42",
    }
    assert [
        call.kwargs["params"]["site"] for call in session.get.call_args_list
    ] == ["medicalsciences", "biology"]


def test_source_id_uses_canonical_question_host_when_api_site_is_an_alias():
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        stackexchange_site="health",
    )
    item = {
        "question_id": 42,
        "title": "How to monitor hair loss?",
        "link": "https://medicalsciences.stackexchange.com/questions/42/example",
        "creation_date": 1797465600,
    }

    source = StackExchangeClient(config=config, session=Mock(), sleep=Mock())._normalize_item(
        item,
        "hair loss",
        "2026-12-20T00:00:00+00:00",
    )

    assert source is not None
    assert source.source_id == "stackexchange-medicalsciences-42"
    assert source.provenance["site"] == "medicalsciences"
    assert source.provenance["requested_site"] == "health"
    assert source.platform == "Stack Exchange (medicalsciences)"


def test_default_stackexchange_sites_avoid_the_health_alias():
    config = Settings(_env_file=None)
    assert config.stackexchange_site_list == (
        "medicalsciences",
        "biology",
        "chemistry",
        "skeptics",
    )


def test_search_respects_backoff_before_next_request():
    config = Settings(_env_file=None, source_provider="stackexchange")
    session = Mock()
    session.get.side_effect = [
        FakeResponse(200, {"items": [], "has_more": False, "backoff": 2}),
        FakeResponse(200, {"items": [], "has_more": False}),
    ]
    sleep = Mock()
    client = StackExchangeClient(config=config, session=session, sleep=sleep)

    result = client.fetch_topics(("hair fall", "hair growth"))

    sleep.assert_called_once_with(2.0)
    assert len(result.events) == 2
    assert not result.warnings


def test_rate_limit_stops_remaining_topics_without_retrying():
    config = Settings(_env_file=None, source_provider="stackexchange")
    session = Mock()
    session.get.return_value = FakeResponse(429, {"error_id": 502})
    client = StackExchangeClient(config=config, session=session, sleep=Mock())

    result = client.fetch_topics(("hair fall", "hair growth"))

    assert result.discussions == []
    assert len(result.events) == 1
    assert result.events[0]["status_code"] == 429
    assert session.get.call_count == 1


def test_transient_server_error_retries_with_a_bounded_delay():
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        retry_attempts=2,
        retry_jitter_seconds=0,
    )
    session = Mock()
    session.get.side_effect = [
        FakeResponse(503, {}),
        FakeResponse(200, {"items": [], "has_more": False, "quota_remaining": 10}),
    ]
    sleep = Mock()
    client = StackExchangeClient(config=config, session=session, sleep=sleep)

    result = client.fetch_topics(("hair fall",))

    assert session.get.call_count == 2
    sleep.assert_called_once_with(1)
    assert len(result.events) == 1
    assert result.events[0]["status_code"] == 200


def test_retry_delay_adds_bounded_jitter(monkeypatch):
    config = Settings(
        _env_file=None,
        source_provider="stackexchange",
        retry_attempts=2,
        retry_jitter_seconds=0.25,
    )
    session = Mock()
    session.get.side_effect = [
        FakeResponse(503, {}),
        FakeResponse(200, {"items": [], "has_more": False}),
    ]
    sleep = Mock()
    monkeypatch.setattr(
        "backend.app.services.stackexchange_client.random.uniform",
        lambda lower, upper: 0.25,
    )
    client = StackExchangeClient(config=config, session=session, sleep=sleep)

    client.fetch_topics(("hair fall",))

    sleep.assert_called_once_with(1.25)


def test_exhausted_quota_stops_remaining_topics_after_preserving_results():
    config = Settings(_env_file=None, source_provider="stackexchange")
    session = Mock()
    session.get.return_value = FakeResponse(
        200,
        {"items": [], "has_more": False, "quota_remaining": 0},
    )
    client = StackExchangeClient(config=config, session=session, sleep=Mock())

    result = client.fetch_topics(("hair fall", "hair growth"))

    assert len(result.events) == 1
    assert session.get.call_count == 1
    assert any("quota is exhausted" in warning for warning in result.warnings)


def test_throttle_error_code_stops_remaining_topics():
    config = Settings(_env_file=None, source_provider="stackexchange")
    session = Mock()
    session.get.return_value = FakeResponse(
        400,
        {"error_id": 502, "error_name": "throttle_violation"},
    )
    client = StackExchangeClient(config=config, session=session, sleep=Mock())

    result = client.fetch_topics(("hair fall", "hair growth"))

    assert len(result.events) == 1
    assert result.events[0]["error_code"] == "throttle_violation"
    assert session.get.call_count == 1


def test_page_size_cannot_exceed_controlled_limit():
    config = Settings(_env_file=None, source_provider="stackexchange")

    try:
        StackExchangeClient(config=config, page_size=51)
    except ValueError as error:
        assert "between 1 and 50" in str(error)
    else:
        raise AssertionError("Page sizes over 50 must be rejected.")


def test_stackexchange_site_list_includes_primary_site_and_unique_configured_sites():
    config = Settings(
        _env_file=None,
        stackexchange_site="medicalsciences",
        stackexchange_sites="medicalsciences,biology,medicalsciences",
    )

    assert config.stackexchange_site_list == ("medicalsciences", "biology")
