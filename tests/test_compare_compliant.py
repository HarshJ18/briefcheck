"""Tests for compliant posts producing PASS verdicts."""

from pathlib import Path

from briefcheck.compare import compare_brief, post_overall_verdict
from briefcheck.extract.rules import RulesExtractor
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def test_b1_p1_fully_compliant_passes_all_checks() -> None:
    brief_text = (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B1", brief_text).requirements

    p1 = normalize_post(
        RawPost(
            post_id="P1",
            brief_id="B1",
            creator="@AlexRivers",
            platform="Instagram",
            format="Reel",
            caption="#ad Morning barrier boost with #LumenGlow and #LumenSkincare!",
            caption_truncated=False,
            posted_at="2026-11-18T18:30:00+05:30",
            hashtags=["#LumenGlow"],
            has_media_disclosure_label=True,
        )
    )
    p1_b = normalize_post(
        RawPost(
            post_id="P1b",
            brief_id="B1",
            creator="alexrivers",
            platform="instagram",
            format="reel",
            caption="#sponsored Second reel with #LumenGlow #LumenSkincare",
            caption_truncated=False,
            posted_at="2026-11-19T12:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )

    findings = compare_brief("B1", reqs, [p1, p1_b])
    assert all(f.verdict == Verdict.PASS for f in findings)
    assert all(f.reason_code == ReasonCode.PASS_SATISFIED for f in findings)
    assert post_overall_verdict(findings, "P1") == Verdict.PASS
    assert post_overall_verdict(findings, "P1b") == Verdict.PASS


def test_normalize_detects_inline_hashtags_and_ignores_substring_ad() -> None:
    p = normalize_post(
        RawPost(
            post_id="PX",
            brief_id="B1",
            creator="alex",
            platform="instagram",
            format="reel",
            caption="#adventure with #LumenGlow",
            caption_truncated=False,
            posted_at="2026-11-18T18:30:00",  # naive -> defaults to IST
            hashtags=["#LumenGlow", "#lumenglow"],
            has_media_disclosure_label=False,
        )
    )
    assert p.hashtags == ["lumenglow", "adventure"]
    assert p.posted_at is not None and p.posted_at.utcoffset().total_seconds() == 5.5 * 3600

