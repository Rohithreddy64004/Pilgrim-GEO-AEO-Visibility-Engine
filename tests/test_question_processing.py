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


def test_scope_accepts_dandruff_hair_fall_and_growth_topics():
    for title in (
        "Dandruff, or something else?",
        "What is the solution for hair fall?",
        "Why do men have a greater chance of suffering from hair loss?",
    ):
        source = SourceDiscussion(
            source_id=f"stackexchange-health-{title}",
            title=title,
            original_question=title,
            source_type="stackexchange",
        )
        assert exclusion_reason(source) is None


def test_scope_rejects_genetics_treatment_and_unrelated_body_topics():
    exclusions = {
        "Can hair colour be changed by knocking out pigmentation genes with CRISPR?":
            "About hair genetics or pigmentation rather than hair-care choices.",
        "Is it possible to transplant melanocytes inside the hair follicle?":
            "About surgical hair transplantation, outside non-medical hair care.",
        "What treatments are available for dandruff and psoriasis?":
            "About medical treatment efficacy rather than routine hair-care choices.",
        "What is the best treatment that has actually worked for alopecia areata?":
            "About medical treatment efficacy rather than routine hair-care choices.",
        "Do hairs in the ear respond to shampoo?":
            "About non-scalp hair or hair-follicle biology, not scalp hair care.",
        "Any benefits to acne and dandruff from the oil?":
            "Primarily about unrelated skin concerns, not scalp hair care.",
        "Why avoid infection in lacerations to the scalp?":
            "About a medical condition or procedure, not routine hair care.",
        "Does scalp tissue expander implantation affect hair?":
            "About a medical condition or procedure, not routine hair care.",
        "Why does scalp hair become grey first?":
            "About hair genetics or pigmentation rather than hair-care choices.",
        "Is there a link between hair color and the number of hair follicles?":
            "About hair genetics or pigmentation rather than hair-care choices.",
        "Can neuronal signals be reproduced by scalp electrodes?":
            "About a medical condition or procedure, not routine hair care.",
        "Does daily washing reduce body heat and cause hair loss?":
            "About body temperature rather than a scalp hair-care question.",
        "Can I shampoo my carpet with a wet-vac?":
            "About household cleaning or accessories rather than scalp hair care.",
        "Does shampoo sales increase after adding repeat to directions?":
            "About product marketing rather than a consumer hair-care question.",
        "Does biotin supplement increase hair growth?":
            "About nutrition, supplements, or medical monitoring rather than hair care.",
        "Does epilation impact hair growth?":
            "About body-hair grooming rather than scalp hair care.",
        "Does eating brewer’s yeast increase hair growth?":
            "About nutrition, supplements, or medical monitoring rather than hair care.",
        "Does garlic improve hair growth in androgenetic alopecia?":
            "About prescription hair-loss treatment, not a hair-care routine.",
        "Is hair loss related to body building?":
            "About a medical cause or substance association, not a hair-care routine.",
        "Is shampoo or soap a better emulsifier?":
            "About technical product formulation rather than a consumer hair-care question.",
        "Mixing borax and shampoo":
            "About technical product formulation rather than a consumer hair-care question.",
        "What is the effect of hair gel formulation on viscosity?":
            "About technical product formulation rather than a consumer hair-care question.",
        "Can I remove shampoo from a natural horn-comb?":
            "About household cleaning or accessories rather than scalp hair care.",
        "Can hair loss be caused by reduced blood supply?":
            "About a medical cause rather than a hair-care choice.",
        "Is a substance absorbed by the hair or scalp?":
            "About non-scalp hair or hair-follicle biology, not scalp hair care.",
    }

    for title, expected_reason in exclusions.items():
        source = SourceDiscussion(
            source_id=f"stackexchange-biology-{title}",
            title=title,
            original_question=title,
            source_type="stackexchange",
        )
        assert exclusion_reason(source) == expected_reason


def test_scope_rejects_irrelevant_nuclear_submarine_hair_loss():
    source = SourceDiscussion(
        source_id="stackexchange-biology-21229",
        title="Hair loss in a nuclear submarine?",
        original_question="Hair loss in a nuclear submarine?",
        source_type="stackexchange",
    )

    assert exclusion_reason(source) == (
        "Not about scalp hair care or a hair-care routine."
    )


def test_scope_rejects_vague_hair_growth_title():
    source = SourceDiscussion(
        source_id="stackexchange-health-vague",
        title="Strange hair growth behavior",
        original_question="Strange hair growth behavior",
        source_type="stackexchange",
    )

    assert exclusion_reason(source) == (
        "Too vague to identify a specific scalp hair-care question."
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
    store.upsert(
        "question_mentions",
        "mention_id",
        {
            "mention_id": "legacy-stale-mention",
            "source_id": "stackexchange-medicalsciences-1",
            "provider_id": "1",
            "site": "medicalsciences",
            "original_title": "A previously generated unrelated question",
            "question": "Hair loss in a nuclear submarine?",
            "source_url": "https://example.org/stale-mention",
            "published_at": "2023-10-29T01:59:30+00:00",
            "source_type": "stackexchange",
        },
    )
    store.upsert(
        "question_groups",
        "group_id",
        {
            "group_id": "stale-group",
            "question": "Previously included out-of-scope question?",
            "mentions": 99,
            "latest_date": "2023-10-29",
            "example_urls": ["https://example.org/stale"],
            "source_ids": ["stackexchange-medicalsciences-1"],
            "rank_score": 99.0,
        },
    )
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
        "Hair loss in a nuclear submarine?",
    }
    assert all(row["provider_id"] and row["site"] and row["original_title"] for row in mentions)

    groups = store.get_all("question_groups")
    assert len(groups) == 4
    assert any(group["group_id"] == "stale-group" for group in groups)
    current_groups = [group for group in groups if group["group_id"] != "stale-group"]
    assert len(current_groups) == 3
    assert all(
        group["mentions"] == len(set(group["source_ids"])) == 1
        for group in current_groups
    )
    assert all(
        group["source_attributions"][0]["provider_id"]
        and group["source_attributions"][0]["original_title"]
        and group["source_attributions"][0]["site"]
        and group["source_attributions"][0]["published_at"]
        for group in current_groups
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
    assert "stale-group" not in {row["group_id"] for row in rows}
    assert {row["example_urls"] for row in rows} == {
        source["source_url"] for source in sources[:3]
    }

    repeated = process_persisted_stackexchange_questions(store, config.output_dir)

    assert repeated["question_mentions_persisted"] == 0
    assert repeated["exclusions_persisted"] == 0
    assert len(store.get_all("question_mentions")) == 4
    assert len(store.get_all("question_exclusions")) == 2
    assert store.get_all("share_of_voice") == [sov_row]


def test_processing_excludes_duplicate_canonical_urls_without_deleting_sources(tmp_path):
    config = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "output",
    )
    store = DataStore(config)
    canonical = _source(
        "stackexchange-medicalsciences-42",
        "How to accurately monitor hair loss?",
        "medicalsciences",
    )
    alias = _source(
        "stackexchange-health-42",
        "How to accurately monitor hair loss?",
        "health",
    )
    alias["source_url"] = canonical["source_url"]
    store.upsert_many("sources", "source_id", [canonical, alias])

    result = process_persisted_stackexchange_questions(store, config.output_dir)

    assert result["source_records_processed"] == 2
    assert result["questions_extracted"] == 1
    assert result["groups_created"] == 1
    assert result["exclusions_recorded"] == 1
    assert len(store.get_all("sources")) == 2
    assert result["groups"][0]["source_ids"] == ["stackexchange-medicalsciences-42"]
    assert result["groups"][0]["mentions"] == 1
    exclusion = store.get_all("question_exclusions")[0]
    assert exclusion["source_id"] == "stackexchange-health-42"
    assert exclusion["reason"] == (
        "Duplicate source URL; retained the canonical record and excluded this alias from grouping."
    )

    repeated = process_persisted_stackexchange_questions(store, config.output_dir)
    assert repeated["question_mentions_persisted"] == 0
    assert repeated["exclusions_persisted"] == 0
    assert len(store.get_all("sources")) == 2
