"""Tests for malformed/schema-invalid LLM output and hallucinated evidence quotes."""

import json
from pathlib import Path

from briefcheck.compare import compare_brief
from briefcheck.extract.llm import LLMExtractor
from briefcheck.llm_client import MockLLMClient
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def _b1_text() -> str:
    return (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")


def test_invalid_json_twice_falls_back_to_rules_with_degraded_flag() -> None:
    client = MockLLMClient(["not json at all", "still {broken json"])
    result = LLMExtractor(client).extract("B1", _b1_text())

    assert len(client.calls) == 2
    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True
    assert len(result.errors) == 1
    assert len(result.requirements) == 5


def test_wrong_schema_and_missing_fields_fallback_to_rules() -> None:
    # Missing required 'requirements' key on attempt 1, missing 'type'/'id' on attempt 2
    bad_schema_1 = json.dumps({"clauses": []})
    bad_schema_2 = json.dumps({"requirements": [{"value": "lumenglow"}]})
    client = MockLLMClient([bad_schema_1, bad_schema_2])

    result = LLMExtractor(client).extract("B1", _b1_text())
    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True
    assert result.errors
    assert len(result.requirements) == 5


def test_fenced_wrong_type_values_fallback_to_rules() -> None:
    bad_disc = f"```json\n{json.dumps({'requirements': [{'id': '1', 'type': 'DISCLOSURE', 'value': 'just a string'}]})}\n```"
    bad_deliv = json.dumps(
        {"requirements": [{"id": "1", "type": "DELIVERABLE", "value": "two reels"}]}
    )
    client = MockLLMClient([bad_disc, bad_deliv])

    result = LLMExtractor(client).extract("B1", _b1_text())
    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True


def test_hallucinated_quote_dropped_lowers_confidence_and_prevents_violation() -> None:
    text = _b1_text()
    hallucinated = {
        "requirements": [
            {
                "id": "B1-HALLUC",
                "type": "HASHTAG",
                "value": "totallyfakehashtag",
                "mandatory": True,
                "evidence": [
                    {
                        "doc_id": "B1",
                        "start": 0,
                        "end": 42,
                        "quote": "This exact quote does NOT exist in B1.txt",
                    }
                ],
                "confidence": 0.99,
            }
        ]
    }
    client = MockLLMClient(json.dumps(hallucinated))
    result = LLMExtractor(client).extract("B1", text)

    assert result.extractor_mode == "llm"
    assert len(result.requirements) == 1
    req = result.requirements[0]
    assert req.evidence == []
    assert req.confidence < 0.6

    # Evaluating a post missing #totallyfakehashtag must emit UNKNOWN, never VIOLATION
    post = normalize_post(
        RawPost(
            post_id="P_TEST",
            brief_id="B1",
            creator="alex",
            platform="instagram",
            format="reel",
            caption="#ad #LumenGlow",
            caption_truncated=False,
            posted_at="2026-11-18T12:00:00+05:30",
            hashtags=[],
            has_media_disclosure_label=True,
        )
    )
    findings = compare_brief("B1", result.requirements, [post], degraded=result.degraded)
    assert len(findings) == 1
    assert findings[0].verdict == Verdict.UNKNOWN
    assert findings[0].reason_code == ReasonCode.LOW_CONFIDENCE_EXTRACTION

