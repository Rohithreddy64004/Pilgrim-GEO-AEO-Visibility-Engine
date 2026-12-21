from unittest.mock import Mock

from backend.app.config import Settings
from backend.app.services.reddit_client import (
    REDDIT_SEARCH_ENDPOINT,
    REDDIT_TOKEN_ENDPOINT,
    RedditClient,
)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload


def test_official_reddit_oauth_normalizes_public_question_provenance():
    config = Settings(
        _env_file=None,
        source_provider="reddit",
        reddit_client_id="client-id",
        reddit_client_secret="client-secret",
        reddit_username="username",
        reddit_password="password",
        reddit_user_agent="PilgrimGEO/1.0",
    )
    session = Mock()
    session.post.return_value = FakeResponse(
        200,
        {"access_token": "official-token"},
    )
    session.get.return_value = FakeResponse(
        200,
        {
            "data": {
                "after": None,
                "children": [{
                    "data": {
                        "id": "post-42",
                        "title": "Why is my hair falling out?",
                        "permalink": "/r/HairCare/comments/post-42/example/",
                        "subreddit": "HairCare",
                        "selftext": "I want cautious hair-care guidance.",
                        "created_utc": 1797465600,
                    },
                }],
            },
        },
    )
    client = RedditClient(config=config, session=session)

    result = client.fetch_topics(("hair fall",))

    assert len(result.discussions) == 1
    source = result.discussions[0]
    assert source.source_id == "reddit-haircare-post-42"
    assert source.provider_id == "post-42"
    assert source.original_question == "Why is my hair falling out?"
    assert source.source_url == "https://www.reddit.com/r/HairCare/comments/post-42/example/"
    assert source.platform == "reddit"
    assert source.source_type == "reddit"
    assert source.provenance["subreddit"] == "HairCare"
    assert session.post.call_args.args[0] == REDDIT_TOKEN_ENDPOINT
    assert session.post.call_args.kwargs["auth"] == ("client-id", "client-secret")
    assert session.get.call_args.args[0] == REDDIT_SEARCH_ENDPOINT
    assert session.get.call_args.kwargs["headers"]["Authorization"] == "bearer official-token"


def test_unconfigured_reddit_makes_no_request():
    config = Settings(_env_file=None, source_provider="reddit")
    session = Mock()
    client = RedditClient(config=config, session=session)

    result = client.fetch_topics(("hair fall",))

    assert result.discussions == []
    assert result.warnings
    session.post.assert_not_called()
    session.get.assert_not_called()


def test_reddit_search_retries_bounded_transient_error():
    config = Settings(
        _env_file=None,
        source_provider="reddit",
        reddit_client_id="client-id",
        reddit_client_secret="client-secret",
        reddit_username="username",
        reddit_password="password",
        reddit_user_agent="PilgrimGEO/1.0",
        retry_attempts=2,
        retry_jitter_seconds=0,
    )
    session = Mock()
    session.post.return_value = FakeResponse(
        200,
        {"access_token": "official-token"},
    )
    session.get.side_effect = [
        FakeResponse(503, {}),
        FakeResponse(200, {"data": {"after": None, "children": []}}),
    ]
    sleep = Mock()
    client = RedditClient(config=config, session=session, sleep=sleep)

    result = client.fetch_topics(("hair fall",))

    assert result.discussions == []
    assert session.get.call_count == 2
    sleep.assert_called_once_with(1)
