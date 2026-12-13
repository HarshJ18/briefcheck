"""Tests for intra-brief CONFLICT detection and conflict-aware post evaluation."""

from pathlib import Path

from briefcheck.compare import compare_brief
from briefcheck.extract.rules import RulesExtractor
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def test_b2_conflicting_deadlines_cites_both_spans_and_handles_post_readings() -> None:
    b2_text = (DATA_BRIEFS / "B2.txt").read_text(encoding="utf-8")
    reqs = RulesExtractor().extract("B2", b2_text).requirements

    p3 = normalize_post(
        RawPost(
            post_id="P3",
            brief_id="B2",
            creator="mayaskin",
            platform="instagram",
            format="static",
            caption="#ad #AuraBotanics #CalmMist",
            caption_truncated=False,
            posted_at="2026-11-18T14:00:00+05:30",  # between Nov 15 and Nov 22
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    p4 = normalize_post(
        RawPost(
            post_id="P4",
            brief_id="B2",
            creator="mayaskin",
            platform="instagram",
            format="static",
            caption="#ad #AuraBotanics #CalmMist",
            caption_truncated=False,
            posted_at="2026-11-25T10:00:00+05:30",  # after BOTH Nov 15 and Nov 22
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )

    findings = compare_brief("B2", reqs, [p3, p4])
    conflicts = [f for f in findings if f.verdict == Verdict.CONFLICT]
    assert len(conflicts) == 1
    assert conflicts[0].reason_code == ReasonCode.CONFLICTING_DEADLINES
    assert len(conflicts[0].requirement_evidence) == 2
    assert conflicts[0].post_id is None

    p3_blocked = [
        f for f in findings if f.post_id == "P3" and f.reason_code == ReasonCode.BLOCKED_BY_CONFLICT
    ]
    assert len(p3_blocked) == 1
    assert p3_blocked[0].verdict == Verdict.UNKNOWN

    p4_late = [f for f in findings if f.post_id == "P4" and f.reason_code == ReasonCode.LATE_POST]
    assert len(p4_late) == 1
    assert p4_late[0].verdict == Verdict.VIOLATION
    assert "EVERY conflicting deadline" in p4_late[0].explanation
    assert len(p4_late[0].requirement_evidence) == 2


def test_conflicting_required_and_forbidden_hashtag_blocks_posts() -> None:
    brief = (
        "Required hashtags: #LumenGlow\n"
        "Amendment:\n"
        "Forbidden hashtags: #LumenGlow\n"
    )
    reqs = RulesExtractor().extract("BC1", brief).requirements
    p = normalize_post(
        RawPost(
            post_id="PX1",
            brief_id="BC1",
            creator="alex",
            platform="instagram",
            format="reel",
            caption="#LumenGlow",
            caption_truncated=False,
            posted_at="2026-11-18T10:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    findings = compare_brief("BC1", reqs, [p])
    conflicts = [f for f in findings if f.verdict == Verdict.CONFLICT]
    assert len(conflicts) == 1
    assert conflicts[0].reason_code == ReasonCode.CONFLICTING_HASHTAGS
    assert len(conflicts[0].requirement_evidence) == 2

    post_findings = [f for f in findings if f.post_id == "PX1"]
    assert len(post_findings) == 1
    assert post_findings[0].verdict == Verdict.UNKNOWN
    assert post_findings[0].reason_code == ReasonCode.BLOCKED_BY_CONFLICT


def test_conflicting_deliverables_and_disclosures() -> None:
    brief = (
        "Disclosure: Must include #ad at the start of the caption.\n"
        "Deliverables: 2 Instagram Reels\n"
        "Amendment:\n"
        "Disclosure: Must include #sponsored anywhere in the caption.\n"
        "Deliverables: 4 Instagram Reels\n"
    )
    reqs = RulesExtractor().extract("BC2", brief).requirements
    p = normalize_post(
        RawPost(
            post_id="PX2",
            brief_id="BC2",
            creator="alex",
            platform="instagram",
            format="reel",
            caption="No disclosure at all",
            caption_truncated=False,
            posted_at="2026-11-18T10:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=False,
        )
    )
    findings = compare_brief("BC2", reqs, [p])
    conflict_codes = {f.reason_code for f in findings if f.verdict == Verdict.CONFLICT}
    assert conflict_codes == {
        ReasonCode.CONFLICTING_DELIVERABLES,
        ReasonCode.CONFLICTING_DISCLOSURES,
    }
    # Violates EVERY disclosure reading (#ad missing, #sponsored missing, label False)
    disc_post = [f for f in findings if f.post_id == "PX2"]
    assert disc_post[0].verdict == Verdict.VIOLATION
    assert disc_post[0].reason_code == ReasonCode.MISSING_DISCLOSURE

