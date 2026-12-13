"""Tests for LLMExtractor happy paths, markdown fence stripping, and repair retries."""

import json
from pathlib import Path

from briefcheck.extract.llm import LLMExtractor
from briefcheck.llm_client import MockLLMClient
from briefcheck.models import RequirementType

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def _sample_brief() -> str:
    return (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")


def test_llm_extractor_accepts_fenced_json_and_snaps_nearby_evidence() -> None:
    text = _sample_brief()
    quote = "Required hashtags: #LumenGlow, #LumenSkincare"
    real_idx = text.index(quote)
    payload = {
        "requirements": [
            {
                "id": "B1-R01",
                "brief_id": "B1",
                "type": "HASHTAG",
                "value": "#LumenGlow",
                "mandatory": True,
                "evidence": [
                    {
                        "doc_id": "B1",
                        "start": real_idx + 10,  # slightly off; should snap to real_idx
                        "end": real_idx + 10 + len(quote),
                        "quote": quote,
                    }
                ],
                "confidence": 0.95,
            }
        ]
    }
    fenced = f"```json\n{json.dumps(payload)}\n```"
    client = MockLLMClient(fenced)
    result = LLMExtractor(client).extract("B1", text)

    assert result.extractor_mode == "llm"
    assert result.degraded is False
    assert len(result.requirements) == 1
    req = result.requirements[0]
    assert req.type == RequirementType.HASHTAG
    assert req.value == "lumenglow"
    assert req.evidence[0].start == real_idx
    assert req.evidence[0].end == real_idx + len(quote)


def test_llm_extractor_repairs_once_on_initial_invalid_json() -> None:
    text = _sample_brief()
    quote = "Deadline: 2026-11-20 23:59 IST"
    idx = text.index(quote)
    valid_payload = json.dumps(
        {
            "requirements": [
                {
                    "id": "B1-DL",
                    "type": "DEADLINE",
                    "value": "2026-11-20T23:59:00+05:30",
                    "evidence": [
                        {"doc_id": "B1", "start": idx, "end": idx + len(quote), "quote": quote}
                    ],
                    "confidence": 0.98,
                }
            ]
        }
    )
    client = MockLLMClient(["{not valid json", valid_payload])
    result = LLMExtractor(client).extract("B1", text)

    assert len(client.calls) == 2
    assert "Validation error" in client.calls[1][0]
    assert result.extractor_mode == "llm"
    assert result.degraded is False
    assert len(result.requirements) == 1
    assert result.requirements[0].type == RequirementType.DEADLINE


def test_mock_llm_rules_mirror_extracts_all_brief_requirements() -> None:
    text = _sample_brief()
    result = LLMExtractor(MockLLMClient.rules_mirror()).extract("B1", text)
    assert result.extractor_mode == "llm"
    assert result.degraded is False
    assert len(result.requirements) == 5

