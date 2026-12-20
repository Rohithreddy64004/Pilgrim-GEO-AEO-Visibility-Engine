import os

import pandas as pd
import requests
import streamlit as st


API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 15


st.set_page_config(page_title="Pilgrim GEO/AEO Intelligence", page_icon="🌿", layout="wide")
st.title("Pilgrim GEO/AEO Intelligence")
st.caption("Customer questions, AI-generated recommendations, and source-grounded content opportunities.")


def api_get(path: str) -> dict:
    response = requests.get(f"{API_BASE_URL}{path}", timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


def api_post(path: str) -> dict:
    response = requests.post(f"{API_BASE_URL}{path}", timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


try:
    overview = api_get("/dashboard")
    questions = api_get("/questions").get("groups", [])
    visibility = api_get("/share-of-voice")
    content = api_get("/content").get("drafts", [])
except requests.RequestException as error:
    st.error(f"Cannot load dashboard data from {API_BASE_URL}: {error}")
    st.info("Start the FastAPI service, then refresh this page.")
    st.stop()


mode = overview.get("data_mode") or "no pipeline run yet"
if mode in {"groundsocial_unconfigured", "groundsocial_skipped"}:
    st.warning(
        "No Groundsocial data was collected. Configure GROUNDSOCIAL_API_KEY and run the pipeline; "
        "the app will not substitute synthetic questions or source links."
    )
elif "synthetic" in mode:
    st.warning(
        "Legacy synthetic demo data is present. It is not genuine research and is excluded from "
        "Groundsocial question groups and source counts."
    )

last_run = overview.get("latest_run")
if last_run:
    st.caption(
        f"Last pipeline run: **{last_run.get('status', 'unknown')}** · "
        f"{last_run.get('finished_at') or last_run.get('started_at')} · "
        f"source mode: `{last_run.get('source_mode') or 'not recorded'}` · "
        f"provider: `{last_run.get('source_provider', 'groundsocial')}`"
    )
    for warning in last_run.get("warnings", []):
        st.info(warning)
else:
    st.info("No pipeline execution has been recorded yet.")

if st.button("Run pipeline now", type="primary"):
    try:
        with st.spinner("Running ingestion, question analysis, visibility evaluation, and draft generation..."):
            result = api_post("/pipeline/run")
        st.success(f"Pipeline finished with status: {result['status']}")
        if result.get("warnings"):
            for warning in result["warnings"]:
                st.warning(warning)
        st.rerun()
    except requests.RequestException as error:
        st.error(f"Pipeline request failed: {error}")

metric_columns = st.columns(4)
metric_columns[0].metric("Source discussions", overview.get("source_count", 0))
metric_columns[1].metric("Question groups", overview.get("question_group_count", 0))
metric_columns[2].metric("Content drafts", overview.get("content_draft_count", 0))
metric_columns[3].metric("Visibility rows", overview.get("share_of_voice_row_count", 0))

st.header("Customer question trends")
if questions:
    question_frame = pd.DataFrame(questions)
    if "example_urls" in question_frame:
        question_frame["source links"] = question_frame["example_urls"].apply(
            lambda urls: " · ".join(urls or [])
        )
    display_columns = [
        column
        for column in ("question", "mentions", "latest_date", "source links")
        if column in question_frame.columns
    ]
    st.dataframe(question_frame[display_columns], width="stretch", hide_index=True)
    for group in questions[:10]:
        for url in group.get("example_urls", []):
            st.markdown(f"- [{group['question']}]({url})")
else:
    st.info("Question groups will appear after the first pipeline run.")

st.subheader("Source provenance")
provenance = overview.get("source_provenance", {})
st.caption(
    f"Provider: {provenance.get('provider', 'Groundsocial')} · "
    f"Endpoint: {provenance.get('endpoint', 'not recorded')}"
)
if provenance.get("platform_counts"):
    st.write("Sources by platform", provenance["platform_counts"])
recent_queries = provenance.get("recent_queries", [])
if recent_queries:
    query_frame = pd.DataFrame(recent_queries)
    visible_columns = [
        column
        for column in (
            "topic",
            "fetched_at",
            "status_code",
            "result_count",
            "credits_used",
            "credits_remaining",
            "error_code",
        )
        if column in query_frame.columns
    ]
    st.dataframe(query_frame[visible_columns], width="stretch", hide_index=True)

recent_sources = provenance.get("recent_sources", [])
if recent_sources:
    st.subheader("Recent source records")
    source_frame = pd.DataFrame(recent_sources)
    visible_source_columns = [
        column
        for column in (
            "question",
            "provider_id",
            "platform",
            "published_at",
            "topic",
            "request_id",
            "fetched_at",
            "source_url",
        )
        if column in source_frame.columns
    ]
    st.dataframe(
        source_frame[visible_source_columns],
        column_config={"source_url": st.column_config.LinkColumn("Source URL")},
        width="stretch",
        hide_index=True,
        alt="Recent Groundsocial questions with original source and request provenance",
    )

st.header("AI-generated share of voice")
st.caption(overview.get("visibility_note", "Model-generated recommendations are not market-share data."))
visibility_rows = visibility.get("rows", [])
if visibility_rows:
    visibility_frame = pd.DataFrame(visibility_rows)
    model_names = sorted(visibility_frame["model"].unique())
    selected_model = st.selectbox("Compare Gemini model", model_names)
    selected_frame = visibility_frame[visibility_frame["model"] == selected_model]
    st.bar_chart(selected_frame.set_index("brand")["share_percent"])
    st.dataframe(
        selected_frame[["run_date", "model", "brand", "answers_mentioning", "total_questions", "share_percent"]],
        width="stretch",
        hide_index=True,
    )
    if len(model_names) > 1:
        st.subheader("Model comparison")
        comparison = visibility_frame.pivot_table(
            index="brand",
            columns="model",
            values="share_percent",
            aggfunc="last",
        )
        st.bar_chart(comparison)
else:
    st.info(
        "No model-generated recommendation results are available. Configure GEMINI_API_KEY and "
        "run the pipeline; the app does not create simulated answers."
    )

st.header("Content recommendations")
if content:
    for draft in content:
        with st.expander(draft["file"].replace("-", " ").removesuffix(".md").title()):
            st.markdown(draft["content"])
else:
    st.info("Three drafts will be generated from the highest-priority question groups.")
