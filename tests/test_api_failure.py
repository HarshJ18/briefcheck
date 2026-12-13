"""Tests for LLM API timeouts, HTTP 500/429 retries, fallback, and zero false VIOLATIONs."""

import json
from pathlib import Path

import httpx
import pytest

from briefcheck.compare import compare_brief
from briefcheck.extract.llm import LLMExtractor
from briefcheck.llm_client import HttpLLMClient, LLMHTTPError, MockLLMClient
from briefcheck.models import RawPost, ReasonCode, Verdict
from briefcheck.normalize import normalize_post

DATA_BRIEFS = Path(__file__).resolve().parents[1] / "data" / "briefs"


def _b1_text() -> str:
    return (DATA_BRIEFS / "B1.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "exc",
    [
        TimeoutError("socket timed out"),
        LLMHTTPError(500, "Internal Server Error"),
        LLMHTTPError(429, "Rate limit exceeded"),
    ],
)
def test_api_failure_on_mock_client_falls_back_without_false_violations(exc: Exception) -> None:
    client = MockLLMClient(exc)
    result = LLMExtractor(client).extract("B1", _b1_text())

    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True
    assert result.errors
    assert len(result.requirements) == 5

    # A noncompliant post under degraded fallback must NOT become VIOLATION
    p2 = normalize_post(
        RawPost(
            post_id="P2",
            brief_id="B1",
            creator="alexrivers",
            platform="instagram",
            format="reel",
            caption="Missing disclosure #LumenGlow #LumenSkincare",
            caption_truncated=False,
            posted_at="2026-11-19T20:15:00+05:30",
            hashtags=[],
            has_media_disclosure_label=False,
        )
    )
    findings = compare_brief("B1", result.requirements, [p2], degraded=result.degraded)
    assert all(f.verdict != Verdict.VIOLATION for f in findings)
    assert any(
        f.verdict == Verdict.UNKNOWN and f.reason_code == ReasonCode.EXTRACTION_DEGRADED
        for f in findings
    )


def test_http_llm_client_retries_429_and_500_with_backoff_then_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, text="rate limited")
        if attempts == 2:
            return httpx.Response(500, text="server error")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps({"requirements": []})}}]},
        )

    client = HttpLLMClient(
        base_url="http://mock.local/v1",
        model="mock-model",
        max_retries=2,
        base_delay=0.5,
        sleep=sleeps.append,
        transport=httpx.MockTransport(handler),
    )
    raw = client.complete("test prompt", timeout=5.0)
    assert json.loads(raw) == {"requirements": []}
    assert attempts == 3
    assert sleeps == [0.5, 1.0]


def test_http_llm_client_exhausts_retries_on_500_and_triggers_fallback() -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream down")

    client = HttpLLMClient(
        base_url="http://mock.local/v1",
        model="mock-model",
        max_retries=2,
        base_delay=0.25,
        sleep=sleeps.append,
        transport=httpx.MockTransport(handler),
    )
    result = LLMExtractor(client).extract("B1", _b1_text())
    assert sleeps == [0.25, 0.5]
    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True
    assert "HTTP 500" in result.errors[0]


def test_http_llm_client_timeout_exhaustion_falls_back_gracefully() -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client = HttpLLMClient(
        base_url="http://mock.local/v1",
        model="mock-model",
        max_retries=1,
        base_delay=0.1,
        sleep=sleeps.append,
        transport=httpx.MockTransport(handler),
    )
    result = LLMExtractor(client).extract("B1", _b1_text())
    assert sleeps == [0.1]
    assert result.extractor_mode == "llm_fallback_rules"
    assert result.degraded is True
    assert "timed out" in result.errors[0].lower()

