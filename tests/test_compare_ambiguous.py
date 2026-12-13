"""Tests ensuring missing, truncated, or ambiguous inputs yield UNKNOWN, never VIOLATION."""

from pathlib import Path

from briefcheck.compare import compare_brief
from briefcheck.extract.rules import RulesExtractor
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def test_truncated_caption_never_produces_missing_hashtag_violation() -> None:
    b5_text = (DATA_BRIEFS / "B5.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B5", b5_text).requirements

    p10 = normalize_post(
        RawPost(
            post_id="P10",
            brief_id="B5",
            creator="kabirmoves",
            platform="instagram",
            format="static",
            caption="Morning track session hydration check before...",
            caption_truncated=True,
            posted_at="2026-11-23T08:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=None,
        )
    )
    findings = [f for f in compare_brief("B5", reqs, [p10]) if f.post_id == "P10"]
    truncated = [f for f in findings if f.reason_code == ReasonCode.TRUNCATED_CAPTION]
    assert len(truncated) == 3  # 2 hashtags + 1 disclosure
    assert all(f.verdict == Verdict.UNKNOWN for f in truncated)
    assert all(f.verdict != Verdict.VIOLATION for f in findings)


def test_null_timestamp_yields_unknown_no_timestamp() -> None:
    b4_text = (DATA_BRIEFS / "B4.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B4", b4_text).requirements

    p8 = normalize_post(
        RawPost(
            post_id="P8",
            brief_id="B4",
            creator="priyabrews",
            platform="instagram",
            format="reel",
            caption="Paid Partnership — iced desk brew #TerraRoast #ColdBrewRitual",
            caption_truncated=False,
            posted_at=None,
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    findings = [f for f in compare_brief("B4", reqs, [p8]) if f.post_id == "P8"]
    no_ts = [f for f in findings if f.reason_code == ReasonCode.NO_TIMESTAMP]
    assert len(no_ts) == 1
    assert no_ts[0].verdict == Verdict.UNKNOWN


def test_b3_ambiguous_disclosure_and_null_media_label_is_unknown() -> None:
    b3_text = (DATA_BRIEFS / "B3.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B3", b3_text).requirements

    p5 = normalize_post(
        RawPost(
            post_id="P5",
            brief_id="B3",
            creator="rohancreates",
            platform="instagram",
            format="reel",
            caption="#ad #VedaPure #BarrierCare",
            caption_truncated=False,
            posted_at="2026-11-24T12:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    p6 = normalize_post(
        RawPost(
            post_id="P6",
            brief_id="B3",
            creator="rohancreates",
            platform="instagram",
            format="reel",
            caption="Quick winter skin check using #VedaPure and #BarrierCare.",
            caption_truncated=False,
            posted_at="2026-11-25T16:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=None,
        )
    )

    findings = compare_brief("B3", reqs, [p5, p6])
    p5_disc = [f for f in findings if f.post_id == "P5" and f.reason_code == ReasonCode.PASS_SATISFIED]
    assert len(p5_disc) >= 1
    p6_disc = [
        f
        for f in findings
        if f.post_id == "P6" and f.reason_code == ReasonCode.POSSIBLE_MEDIA_DISCLOSURE
    ]
    assert len(p6_disc) == 1
    assert p6_disc[0].verdict == Verdict.UNKNOWN


def test_open_deliverable_window_shortfall_is_unknown_not_violation() -> None:
    b1_text = (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B1", b1_text).requirements
    p1 = normalize_post(
        RawPost(
            post_id="P1",
            brief_id="B1",
            creator="alexrivers",
            platform="instagram",
            format="reel",
            caption="#ad #LumenGlow #LumenSkincare",
            caption_truncated=False,
            posted_at="2026-11-18T18:30:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    findings = compare_brief("B1", reqs, [p1])
    deliv = [f for f in findings if f.post_id is None]
    assert len(deliv) == 1
    assert deliv[0].verdict == Verdict.UNKNOWN
    assert deliv[0].reason_code == ReasonCode.DELIVERABLE_WINDOW_OPEN

