"""Tests for JSON report round-tripping and static HTML dashboard rendering."""

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from briefcheck.compare import summarize_findings
from briefcheck.models import (
    DeliverableValue,
    Evidence,
    FieldRef,
    Finding,
    ReasonCode,
    Requirement,
    RequirementType,
    RunReport,
    Verdict,
)
from briefcheck.report import export_html, export_json, render_dashboard

IST = ZoneInfo("Asia/Kolkata")


def _sample_report(*, degraded: bool = False) -> RunReport:
    reqs = [
        Requirement(
            id="B1-R01",
            brief_id="B1",
            type=RequirementType.HASHTAG,
            value="lumenglow",
            evidence=[Evidence(doc_id="B1", start=0, end=29, quote="Required hashtags: #LumenGlow")],
        ),
        Requirement(
            id="B5-R04",
            brief_id="B5",
            type=RequirementType.DELIVERABLE,
            value=DeliverableValue(format="reel", count=2, platform="instagram", period_ended=True),
            evidence=[Evidence(doc_id="B5", start=10, end=38, quote="Deliverables: 2 Instagram Reels")],
        ),
    ]
    findings = [
        Finding(
            brief_id="B1",
            post_id="P1",
            requirement_ids=["B1-R01"],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation="Hashtag present.",
            requirement_evidence=reqs[0].evidence,
            post_evidence=[Evidence(doc_id="P1", start=4, end=14, quote="#LumenGlow")],
        ),
        Finding(
            brief_id="B1",
            post_id="P2",
            requirement_ids=["B1-R01"],
            verdict=Verdict.VIOLATION,
            reason_code=ReasonCode.MISSING_HASHTAG,
            explanation="Missing hashtag in full caption.",
            requirement_evidence=reqs[0].evidence,
            post_evidence=[FieldRef(post_id="P2", field="caption", value="<script>alert(1)</script>")],
        ),
        Finding(
            brief_id="B3",
            post_id="P6",
            requirement_ids=["B3-R02"],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.POSSIBLE_MEDIA_DISCLOSURE,
            explanation="Media label is null.",
            requirement_evidence=[],
            post_evidence=[],
        ),
        Finding(
            brief_id="B2",
            post_id=None,
            requirement_ids=["B2-R03", "B2-R04"],
            verdict=Verdict.CONFLICT,
            reason_code=ReasonCode.CONFLICTING_DEADLINES,
            explanation="Two deadlines contradict.",
            requirement_evidence=[
                Evidence(doc_id="B2", start=100, end=129, quote="Deadline: 2026-11-15 23:59 IST"),
                Evidence(doc_id="B2", start=300, end=329, quote="Deadline: 2026-11-22 23:59 IST"),
            ],
            post_evidence=[],
        ),
    ]
    return RunReport(
        run_id="run-test1234",
        generated_at=datetime(2026, 12, 9, 11, 0, tzinfo=IST),
        extractor_mode="llm_fallback_rules" if degraded else "rules",
        degraded=degraded,
        errors=["HTTP 500 fallback"] if degraded else [],
        requirements=reqs,
        findings=findings,
        summary=summarize_findings(findings),
    )


def test_json_export_round_trips_through_pydantic(tmp_path: Path) -> None:
    report = _sample_report()
    out_json = export_json(report, tmp_path / "report.json")
    loaded = RunReport.model_validate_json(out_json.read_text(encoding="utf-8"))
    assert loaded == report


def test_html_dashboard_contains_verdicts_evidence_and_valid_embedded_json(tmp_path: Path) -> None:
    report = _sample_report(degraded=True)
    out_html = export_html(report, tmp_path / "dashboard.html")
    html = out_html.read_text(encoding="utf-8")

    for label in ["PASS", "VIOLATION", "UNKNOWN", "CONFLICT"]:
        assert label in html
    assert "cdn.tailwindcss.com" in html
    assert "alpinejs" in html
    assert "prefers-color-scheme: dark" in html
    assert "@media print" in html
    assert 'role="dialog"' in html
    assert "DEGRADED EXTRACTION MODE" in html
    assert "HTTP 500 fallback" in html

    # Embedded RunReport JSON inside <script type="application/json"> must be valid and lossless
    match = re.search(
        r'<script[^>]+id="briefcheck-data"[^>]+type="application/json"[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    raw_json = match.group(1).replace("<\\/", "</")
    embedded = RunReport.model_validate_json(raw_json)
    assert embedded == report
    assert "<script>alert(1)</script>" in raw_json
    # Outside the JSON script tag, raw <script> must not be injected into rendered HTML
    html_without_json = html.replace(match.group(1), "")
    assert "<script>alert(1)</script>" not in html_without_json
    assert render_dashboard(_sample_report(degraded=False))

