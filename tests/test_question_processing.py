import csv

from backend.app.config import Settings
from backend.app.database import DataStore
from backend.app.models import SourceDiscussion
from backend.app.services.question_processing import process_persisted_stackexchange_questions
from backend.app.services.question_scope import exclusion_reason


def _source(source_id: str, title: str, site: str = "medicalsciences") -> dict:
    provider_id = source_id.rsplit("-", 1)[-1]
    return {
        "source_id": source_id,
        "provider_id": provider_id,
        "source_url": f"https://{site}.stackexchange.com/questions/{provider_id}/source-title",
        "title": title,
        "text": "",
        "original_question": title,
        "platform": f"Stack Exchange ({site})",
        "published_at": "2023-10-29T01:59:30+00:00",
        "source_type": "stackexchange",
        "provenance": {"site": site},
        "extracted": False,
    }


def test_scope_explains_plural_vitamin_topic_exclusion():
    source = SourceDiscussion(
        source_id="stackexchange-medicalsciences-338",
        title="How can one measure if vitamins are really helping a patient to delay hair loss?",
        original_question="How can one measure if vitamins are really helping a patient to delay hair loss?",
        source_type="stackexchange",
    )

    assert exclusion_reason(source) == (
        "About nutrition, supplements, or medical monitoring rather than hair care."
    )


def test_offline_question_processing_preserves_evidence_and_exclusions(tmp_path):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    sources = [
        _source("stackexchange-medicalsciences-1", "Does daily hair wash cause hair loss?"),
        _source("stackexchange-medicalsciences-2", "How to accurately monitor hair loss?"),
        _source(
            "stackexchange-biology-3",
            "Does the duration of the head-hair growth phase differ?",
            site="biology",
        ),
        _source("stackexchange-biology-4", "Does body hair growth require more protein?", "biology"),
        _source("stackexchange-medicalsciences-5", "Is eyebrow hair loss common?", "medicalsciences"),
    ]
    store.upsert_many("sources", "source_id", sources)
    sov_row = {
        "row_id": "keep-this-row",
        "run_date": "2026-12-20",
        "model": "existing-model",
        "brand": "Pilgrim",
        "answers_mentioning": 1,
        "total_questions": 1,
        "question_set_version": "test",
    }
    store.upsert("share_of_voice", "row_id", sov_row)

    result = process_persisted_stackexchange_questions(store, config.output_dir)

    assert result["source_records_processed"] == 5
    assert result["questions_extracted"] == 3
    assert result["groups_created"] == 3
    assert result["exclusions_recorded"] == 2
    assert result["question_mentions_persisted"] == 3
    assert result["exclusions_persisted"] == 2

    mentions = store.get_all("question_mentions")
    assert {row["question"] for row in mentions} == {
        "Does daily hair wash cause hair loss?",
        "How to accurately monitor hair loss?",
        "Does the duration of the head-hair growth phase differ?",
    }
    assert all(row["provider_id"] and row["site"] and row["original_title"] for row in mentions)

    groups = store.get_all("question_groups")
    assert len(groups) == 3
    assert all(group["mentions"] == len(set(group["source_ids"])) == 1 for group in groups)
    assert all(
        group["source_attributions"][0]["provider_id"]
        and group["source_attributions"][0]["original_title"]
        and group["source_attributions"][0]["site"]
        and group["source_attributions"][0]["published_at"]
        for group in groups
    )
    exclusions = store.get_all("question_exclusions")
    assert len(exclusions) == 2
    assert all(row["reason"] and row["source_url"] for row in exclusions)
    assert all(row["extracted"] is True for row in store.get_all("sources"))
    assert store.get_all("share_of_voice") == [sov_row]

    with (config.output_dir / "questions.csv").open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    assert reader.fieldnames == [
        "group_id",
        "question",
        "mentions",
        "latest_date",
        "example_urls",
    ]
    assert len(rows) == 3
    assert {row["example_urls"] for row in rows} == {
        source["source_url"] for source in sources[:3]
    }

    repeated = process_persisted_stackexchange_questions(store, config.output_dir)

    assert repeated["question_mentions_persisted"] == 0
    assert repeated["exclusions_persisted"] == 0
    assert len(store.get_all("question_mentions")) == 3
    assert len(store.get_all("question_exclusions")) == 2
    assert store.get_all("share_of_voice") == [sov_row]
