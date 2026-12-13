"""Unit tests for the deterministic RulesExtractor."""

from pathlib import Path

from briefcheck.extract.rules import IST, RulesExtractor
from briefcheck.models import DeliverableValue, DisclosureValue, RequirementType

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def _load_brief(brief_id: str) -> str:
    return (DATA_BRIEFS / f"{brief_id}.txt").read_text(encoding="utf-8")


def test_extract_b1_clear_brief_with_exact_evidence_offsets() -> None:
    text = _load_brief("B1")
    result = RulesExtractor().extract("B1", text)

    assert result.extractor_mode == "rules"
    assert result.degraded is False
    assert result.errors == []

    by_type: dict[RequirementType, list] = {t: [] for t in RequirementType}
    for req in result.requirements:
        by_type[req.type].append(req)
        for ev in req.evidence:
            assert ev.doc_id == "B1"
            assert text[ev.start : ev.end] == ev.quote

    assert [r.value for r in by_type[RequirementType.HASHTAG]] == ["lumenglow", "lumenskincare"]
    assert len(by_type[RequirementType.DISCLOSURE]) == 1
    disc = by_type[RequirementType.DISCLOSURE][0]
    assert isinstance(disc.value, DisclosureValue)
    assert disc.value.accepted_tags == ["#ad", "#sponsored"]
    assert disc.value.placement == "caption_start"
    assert disc.ambiguous is False

    deliv = by_type[RequirementType.DELIVERABLE][0]
    assert isinstance(deliv.value, DeliverableValue)
    assert deliv.value.count == 2
    assert deliv.value.platform == "instagram"
    assert deliv.value.format == "reel"
    assert deliv.value.period_ended is False

    deadline = by_type[RequirementType.DEADLINE][0]
    assert deadline.ambiguous is False
    assert deadline.value.tzinfo == IST
    assert deadline.value.isoformat() == "2026-11-20T23:59:00+05:30"


def test_extract_b2_captures_both_body_and_amendment_deadlines() -> None:
    text = _load_brief("B2")
    result = RulesExtractor().extract("B2", text)

    deadlines = [r for r in result.requirements if r.type == RequirementType.DEADLINE]
    assert len(deadlines) == 2
    assert deadlines[0].value.isoformat() == "2026-11-15T23:59:00+05:30"
    assert deadlines[1].value.isoformat() == "2026-11-22T23:59:00+05:30"
    assert "Amendment" in (deadlines[1].notes or "")
    for dl in deadlines:
        ev = dl.evidence[0]
        assert text[ev.start : ev.end] == ev.quote


def test_extract_b3_marks_vague_disclosure_ambiguous() -> None:
    text = _load_brief("B3")
    result = RulesExtractor().extract("B3", text)

    disclosures = [r for r in result.requirements if r.type == RequirementType.DISCLOSURE]
    assert len(disclosures) == 1
    assert disclosures[0].ambiguous is True
    assert disclosures[0].value.placement == "unspecified"


def test_extract_b5_marks_deliverable_period_ended() -> None:
    text = _load_brief("B5")
    result = RulesExtractor().extract("B5", text)

    delivs = [r for r in result.requirements if r.type == RequirementType.DELIVERABLE]
    assert len(delivs) == 1
    assert delivs[0].value.count == 2
    assert delivs[0].value.format == "reel"
    assert delivs[0].value.period_ended is True


def test_extract_deadline_without_timezone_or_vague_marks_ambiguous() -> None:
    text_no_tz = "Deadline: 2026-12-01 18:00\n"
    res_no_tz = RulesExtractor().extract("BX", text_no_tz)
    dl_no_tz = res_no_tz.requirements[0]
    assert dl_no_tz.ambiguous is True
    assert dl_no_tz.value.tzinfo == IST

    text_vague = "Deadline: post soon after receiving package\n"
    res_vague = RulesExtractor().extract("BY", text_vague)
    dl_vague = res_vague.requirements[0]
    assert dl_vague.ambiguous is True
    assert dl_vague.value is None


def test_extract_forbidden_hashtag_supported() -> None:
    text = "Required hashtags: #BrandX\nForbidden hashtags: #BrandX\n"
    res = RulesExtractor().extract("BZ", text)
    assert len(res.requirements) == 2
    assert res.requirements[0].forbidden is False
    assert res.requirements[1].forbidden is True
    assert res.requirements[0].value == res.requirements[1].value == "brandx"


def test_extract_deadline_utc_and_numeric_offset() -> None:
    text = "Deadline: 2026-12-01 12:00 UTC\nAmendment:\nDeadline: 2026-12-02T14:30:00+05:30\n"
    res = RulesExtractor().extract("BTZ", text)
    assert len(res.requirements) == 2
    assert res.requirements[0].ambiguous is False
    assert res.requirements[0].value.isoformat() == "2026-12-01T12:00:00+00:00"
    assert res.requirements[1].ambiguous is False
    assert res.requirements[1].value.isoformat() == "2026-12-02T14:30:00+05:30"
