"""Tests for positive non-compliance producing VIOLATION verdicts with evidence."""

from pathlib import Path

from briefcheck.compare import compare_brief
from briefcheck.extract.rules import RulesExtractor
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def test_b1_p2_missing_disclosure_in_full_caption_is_violation() -> None:
    brief_text = (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B1", brief_text).requirements

    p2 = normalize_post(
        RawPost(
            post_id="P2",
            brief_id="B1",
            creator="alexrivers",
            platform="instagram",
            format="reel",
            caption="Evening skincare reset with my favorite serum! #LumenGlow #LumenSkincare",
            caption_truncated=False,
            posted_at="2026-11-19T20:15:00+05:30",
            hashtags=["#LumenGlow", "#LumenSkincare"],
            has_media_disclosure_label=False,
        )
    )

    findings = compare_brief("B1", reqs, [p2])
    disc_findings = [f for f in findings if f.reason_code == ReasonCode.MISSING_DISCLOSURE]
    assert len(disc_findings) == 1
    assert disc_findings[0].verdict == Verdict.VIOLATION
    assert disc_findings[0].requirement_evidence
    assert disc_findings[0].post_evidence


def test_missing_hashtag_in_full_caption_and_placement_violation() -> None:
    brief_text = (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B1", brief_text).requirements
    long_intro = "A" * 140
    p = normalize_post(
        RawPost(
            post_id="P_LATE_TAG",
            brief_id="B1",
            creator="alexrivers",
            platform="instagram",
            format="reel",
            caption=f"{long_intro} #LumenGlow #ad",
            caption_truncated=False,
            posted_at="2026-11-19T10:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=False,
        )
    )
    findings = compare_brief("B1", reqs, [p])
    by_code = {f.reason_code: f for f in findings}
    assert by_code[ReasonCode.MISSING_HASHTAG].verdict == Verdict.VIOLATION
    assert by_code[ReasonCode.DISCLOSURE_PLACEMENT_VIOLATION].verdict == Verdict.VIOLATION


def test_b4_late_post_and_b5_count_shortfall_are_violations() -> None:
    b4_text = (DATA_BRIEFS / "B4.txt").read_text(encoding="utf-8")
    b4_reqs = RulesExtractor().extract("B4", b4_text).requirements
    p7 = normalize_post(
        RawPost(
            post_id="P7",
            brief_id="B4",
            creator="priyabrews",
            platform="instagram",
            format="reel",
            caption="#ad #TerraRoast #ColdBrewRitual",
            caption_truncated=False,
            posted_at="2026-11-19T09:15:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    b4_findings = compare_brief("B4", b4_reqs, [p7])
    late = [f for f in b4_findings if f.reason_code == ReasonCode.LATE_POST]
    assert len(late) == 1
    assert late[0].verdict == Verdict.VIOLATION

    b5_text = (DATA_BRIEFS / "B5.txt").read_text(encoding="utf-8")
    b5_reqs = RulesExtractor().extract("B5", b5_text).requirements
    p9 = normalize_post(
        RawPost(
            post_id="P9",
            brief_id="B5",
            creator="kabirmoves",
            platform="instagram",
            format="reel",
            caption="#ad #AeroHydrate #HydrateSmart",
            caption_truncated=False,
            posted_at="2026-11-22T17:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    b5_findings = compare_brief("B5", b5_reqs, [p9])
    shortfall = [f for f in b5_findings if f.reason_code == ReasonCode.COUNT_SHORTFALL]
    assert len(shortfall) == 1
    assert shortfall[0].verdict == Verdict.VIOLATION
    assert shortfall[0].post_id is None

