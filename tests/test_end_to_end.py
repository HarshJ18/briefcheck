"""End-to-end oracle test matching all 10 synthetic posts and brief checks to data/EXPECTED.md."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from briefcheck.cli import main as cli_main
from briefcheck.cli import run_pipeline
from briefcheck.compare import post_overall_verdict
from briefcheck.models import ReasonCode, RunReport, Verdict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BRIEFS_DIR = PROJECT_ROOT / "data" / "briefs"
POSTS_PATH = PROJECT_ROOT / "data" / "posts" / "posts.json"
EXPECTED_PATH = PROJECT_ROOT / "data" / "EXPECTED.md"


def _parse_expected_oracle() -> tuple[dict[str, tuple[Verdict, ReasonCode]], list[tuple[str, Verdict, ReasonCode]]]:
    """Parse Post Verdicts and Brief-Level Verdicts tables from data/EXPECTED.md."""
    text = EXPECTED_PATH.read_text(encoding="utf-8")
    post_section, brief_section = text.split("## Brief-Level Verdicts", 1)

    post_expected: dict[str, tuple[Verdict, ReasonCode]] = {}
    for line in post_section.splitlines():
        m = re.match(r"^\|\s*(P\d+)\s*\|\s*B\d+\s*\|\s*(\w+)\s*\|\s*(\w+)\s*\|", line)
        if m:
            post_expected[m.group(1)] = (Verdict(m.group(2)), ReasonCode(m.group(3)))

    brief_expected: list[tuple[str, Verdict, ReasonCode]] = []
    for line in brief_section.splitlines():
        m = re.match(r"^\|\s*(B\d+)\s*\|\s*\w+\s*\|\s*(\w+)\s*\|\s*(\w+)\s*\|", line)
        if m:
            brief_expected.append((m.group(1), Verdict(m.group(2)), ReasonCode(m.group(3))))

    return post_expected, brief_expected


def test_end_to_end_rules_and_llm_mock_match_expected_oracle(tmp_path: Path) -> None:
    post_expected, brief_expected = _parse_expected_oracle()
    assert len(post_expected) == 10
    assert len(brief_expected) == 6

    for mode in ("rules", "llm-mock"):
        out_dir = tmp_path / mode
        report = run_pipeline(BRIEFS_DIR, POSTS_PATH, out_dir, extractor_name=mode)

        assert report.degraded is False
        assert (out_dir / "report.json").exists()
        assert (out_dir / "dashboard.html").exists()

        # Verify all 10 posts match EXPECTED.md
        for post_id, (exp_verdict, exp_reason) in post_expected.items():
            actual_verdict = post_overall_verdict(report.findings, post_id)
            assert actual_verdict == exp_verdict, (
                f"[{mode}] {post_id}: expected {exp_verdict}, got {actual_verdict}"
            )
            post_reasons = {f.reason_code for f in report.findings if f.post_id == post_id}
            assert exp_reason in post_reasons, (
                f"[{mode}] {post_id}: expected reason {exp_reason} in {post_reasons}"
            )

        # Verify brief-level findings (B1-B5 deliverables + B2 conflict)
        brief_findings = [f for f in report.findings if f.post_id is None]
        for brief_id, exp_verdict, exp_reason in brief_expected:
            matches = [
                f
                for f in brief_findings
                if f.brief_id == brief_id
                and f.verdict == exp_verdict
                and f.reason_code == exp_reason
            ]
            assert matches, f"[{mode}] Missing brief-level ({brief_id}, {exp_verdict}, {exp_reason})"


def test_cli_module_invocation_generates_valid_artifacts(tmp_path: Path) -> None:
    out_dir = tmp_path / "cli_out"
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT / "src")}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "briefcheck",
            "run",
            "--briefs",
            str(BRIEFS_DIR),
            "--posts",
            str(POSTS_PATH),
            "--out",
            str(out_dir),
            "--extractor",
            "rules",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "briefcheck complete" in proc.stdout

    # Also exercise cli.main in-process for coverage
    in_proc_out = tmp_path / "inproc_out"
    rc = cli_main(
        [
            "run",
            "--briefs",
            str(BRIEFS_DIR),
            "--posts",
            str(POSTS_PATH),
            "--out",
            str(in_proc_out),
            "--extractor",
            "llm-mock",
        ]
    )
    assert rc == 0

    loaded = RunReport.model_validate_json((out_dir / "report.json").read_text(encoding="utf-8"))
    assert loaded.summary["TOTAL"] == len(loaded.findings)
    html = (out_dir / "dashboard.html").read_text(encoding="utf-8")
    assert "briefcheck Compliance Audit" in html
    assert "data:image/svg+xml;base64," in html
    assert "P10" in html
