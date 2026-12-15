"""Optional Streamlit explorer for out/report.json with degradation demo."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from briefcheck.cli import run_pipeline
from briefcheck.llm_client import LLMHTTPError, MockLLMClient
from briefcheck.models import Evidence, RunReport

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "out" / "report.json"

st.set_page_config(page_title="briefcheck Explorer", layout="wide")
st.title("briefcheck — Interactive Compliance Explorer")

with st.sidebar:
    st.header("Demo Graceful Degradation")
    demo_mode = st.radio("Mock failure scenario", ["Malformed LLM JSON", "API Failure (HTTP 500)"])
    if st.button("Rerun Pipeline with Mock Failure"):
        client = (
            MockLLMClient(["{broken json", "still invalid"])
            if demo_mode == "Malformed LLM JSON"
            else MockLLMClient(LLMHTTPError(500, "Upstream 500"))
        )
        run_pipeline(
            ROOT / "data" / "briefs",
            ROOT / "data" / "posts" / "posts.json",
            ROOT / "out",
            extractor_name="llm-mock",
            llm_client=client,
        )
        st.rerun()
    if st.button("Reset to Deterministic Rules"):
        run_pipeline(ROOT / "data" / "briefs", ROOT / "data" / "posts" / "posts.json", ROOT / "out")
        st.rerun()

if not REPORT_PATH.exists():
    run_pipeline(ROOT / "data" / "briefs", ROOT / "data" / "posts" / "posts.json", ROOT / "out")

report = RunReport.model_validate_json(REPORT_PATH.read_text(encoding="utf-8"))

if report.degraded:
    st.warning(f"DEGRADED MODE ({report.extractor_mode}): " + " | ".join(report.errors))
else:
    st.info(f"Run `{report.run_id}` · Extractor `{report.extractor_mode}` · Degraded: `false`")

c1, c2, c3, c4 = st.columns(4)
c1.metric("PASS", report.summary.get("PASS", 0))
c2.metric("VIOLATION", report.summary.get("VIOLATION", 0))
c3.metric("UNKNOWN", report.summary.get("UNKNOWN", 0))
c4.metric("CONFLICT", report.summary.get("CONFLICT", 0))

with st.sidebar:
    st.divider()
    st.header("Filter Findings")
    brief_opts = sorted({f.brief_id for f in report.findings})
    verdict_opts = sorted({f.verdict.value for f in report.findings})
    reason_opts = sorted({f.reason_code.value for f in report.findings})
    sel_briefs = st.multiselect("Brief", brief_opts, default=brief_opts)
    sel_verdicts = st.multiselect("Verdict", verdict_opts, default=verdict_opts)
    sel_reasons = st.multiselect("Reason Code", reason_opts, default=reason_opts)

filtered = [
    f
    for f in report.findings
    if f.brief_id in sel_briefs
    and f.verdict.value in sel_verdicts
    and f.reason_code.value in sel_reasons
]

st.subheader(f"Findings ({len(filtered)})")
st.dataframe(
    [
        {
            "brief_id": f.brief_id,
            "post_id": f.post_id or "BRIEF",
            "verdict": f.verdict.value,
            "reason_code": f.reason_code.value,
            "requirements": ", ".join(f.requirement_ids),
            "explanation": f.explanation,
        }
        for f in filtered
    ],
    use_container_width=True,
)

st.subheader("Evidence Details")
for idx, f in enumerate(filtered, start=1):
    label = f"{idx}. [{f.verdict.value}] {f.brief_id} / {f.post_id or 'BRIEF'} — {f.reason_code.value}"
    with st.expander(label):
        st.write(f.explanation)
        st.markdown("**Brief Evidence**")
        for ev in f.requirement_evidence:
            st.code(f'{ev.doc_id} [{ev.start}:{ev.end}] -> "{ev.quote}"')
        st.markdown("**Post Field / Evidence**")
        for pev in f.post_evidence:
            if isinstance(pev, Evidence):
                st.code(f'{pev.doc_id} [{pev.start}:{pev.end}] -> "{pev.quote}"')
            else:
                st.code(f"{pev.post_id}.{pev.field} = {pev.value!r}")

