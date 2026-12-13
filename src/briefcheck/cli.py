"""Command-line interface and pipeline runner for briefcheck."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from briefcheck.compare import compare_all, summarize_findings
from briefcheck.extract.base import Extractor
from briefcheck.extract.llm import LLMExtractor
from briefcheck.extract.rules import RulesExtractor
from briefcheck.llm_client import HttpLLMClient, LLMClient, MockLLMClient
from briefcheck.models import RawPost, Requirement, RunReport
from briefcheck.normalize import normalize_post
from briefcheck.report import export_html, export_json

IST = ZoneInfo("Asia/Kolkata")


def _select_extractor(extractor_name: str, llm_client: LLMClient | None = None) -> Extractor:
    if extractor_name == "rules":
        return RulesExtractor()
    if extractor_name == "llm-mock":
        return LLMExtractor(llm_client or MockLLMClient.rules_mirror())
    if extractor_name == "llm-http":
        return LLMExtractor(llm_client or HttpLLMClient())
    raise ValueError(f"Unsupported extractor: {extractor_name}")


def run_pipeline(
    briefs_dir: Path,
    posts_path: Path,
    out_dir: Path,
    *,
    extractor_name: str = "rules",
    llm_client: LLMClient | None = None,
) -> RunReport:
    """Execute extraction, normalization, comparison, and JSON/HTML export."""
    extractor = _select_extractor(extractor_name, llm_client=llm_client)

    brief_files = sorted(briefs_dir.glob("*.txt"))
    all_requirements: list[Requirement] = []
    all_errors: list[str] = []
    degraded = False
    modes_seen: set[str] = set()

    for brief_path in brief_files:
        brief_id = brief_path.stem
        text = brief_path.read_text(encoding="utf-8")
        res = extractor.extract(brief_id, text)
        all_requirements.extend(res.requirements)
        all_errors.extend(res.errors)
        degraded = degraded or res.degraded
        modes_seen.add(res.extractor_mode)

    if "llm_fallback_rules" in modes_seen or degraded:
        final_mode = "llm_fallback_rules"
    elif "llm" in modes_seen:
        final_mode = "llm"
    else:
        final_mode = "rules"

    raw_posts_data = json.loads(posts_path.read_text(encoding="utf-8"))
    posts = [normalize_post(RawPost.model_validate(item)) for item in raw_posts_data]

    findings = compare_all(all_requirements, posts, degraded=degraded)
    summary = summarize_findings(findings)

    report = RunReport(
        run_id=f"run-{uuid4().hex[:8]}",
        generated_at=datetime.now(IST),
        extractor_mode=final_mode,
        degraded=degraded,
        errors=all_errors,
        requirements=all_requirements,
        findings=findings,
        summary=summary,
    )

    export_json(report, out_dir / "report.json")
    export_html(report, out_dir / "dashboard.html", posts=posts)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="briefcheck", description="Brief compliance checker")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_cmd = subparsers.add_parser("run", help="Run compliance check and export report")
    run_cmd.add_argument("--briefs", type=Path, required=True, help="Directory of brief .txt files")
    run_cmd.add_argument("--posts", type=Path, required=True, help="Path to posts JSON file")
    run_cmd.add_argument("--out", type=Path, required=True, help="Output directory for artifacts")
    run_cmd.add_argument(
        "--extractor",
        choices=["rules", "llm-mock", "llm-http"],
        default="rules",
        help="Requirement extractor mode (default: rules)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        report = run_pipeline(
            args.briefs,
            args.posts,
            args.out,
            extractor_name=args.extractor,
        )
        print(
            f"briefcheck complete [{report.extractor_mode}, degraded={report.degraded}] -> "
            f"PASS={report.summary.get('PASS', 0)} "
            f"VIOLATION={report.summary.get('VIOLATION', 0)} "
            f"UNKNOWN={report.summary.get('UNKNOWN', 0)} "
            f"CONFLICT={report.summary.get('CONFLICT', 0)} "
            f"(wrote {args.out / 'report.json'} and {args.out / 'dashboard.html'})"
        )
        return 0
    return 1  # pragma: no cover


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

