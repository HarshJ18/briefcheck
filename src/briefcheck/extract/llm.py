"""LLM-backed requirement extractor with schema validation, single repair retry, and fallback."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from briefcheck.extract.base import ExtractionResult, Extractor
from briefcheck.extract.rules import RulesExtractor
from briefcheck.llm_client import LLMClient, LLMError
from briefcheck.models import (
    DeliverableValue,
    DisclosureValue,
    Evidence,
    Requirement,
    RequirementType,
)
from briefcheck.normalize import normalize_timestamp

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)
_LOW_CONFIDENCE_FALLBACK = 0.35


class _RawLLMRequirement(BaseModel):
    """Loose intermediate schema before strict typed Requirement conversion."""

    id: str
    brief_id: str | None = None
    type: RequirementType
    value: Any = None
    mandatory: bool = True
    forbidden: bool = False
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    ambiguous: bool = False
    notes: str | None = None


class _LLMExtractionPayload(BaseModel):
    requirements: list[_RawLLMRequirement]


def strip_markdown_fences(raw: str) -> str:
    """Strip surrounding ```json ... ``` markdown code fences if present."""
    match = _FENCE_RE.match(raw.strip())
    if match:
        return match.group(1).strip()
    return raw.strip()


def _build_extraction_prompt(brief_id: str, text: str) -> str:
    return (
        "Extract compliance requirements from the campaign brief as strict JSON matching "
        '{"requirements": [{"id", "brief_id", "type": "HASHTAG|DISCLOSURE|DELIVERABLE|DEADLINE", '
        '"value", "mandatory", "forbidden", "evidence": [{"doc_id", "start", "end", "quote"}], '
        '"confidence", "ambiguous", "notes"}]}.\n'
        "Return JSON ONLY.\n"
        f"BRIEF_ID: {brief_id}\n"
        "--- BRIEF START ---\n"
        f"{text}\n"
        "--- BRIEF END ---"
    )


def _build_repair_prompt(brief_id: str, bad_output: str, error_msg: str) -> str:
    return (
        f"Your previous JSON output for brief {brief_id} was invalid.\n"
        f"Validation error: {error_msg}\n"
        "Return ONLY valid JSON matching the required schema without markdown prose.\n"
        f"Previous output:\n{bad_output}"
    )


def _ground_evidence(brief_id: str, ev_list: list[Evidence], source_text: str) -> list[Evidence]:
    """Verify every quoted span actually appears in source_text (anti-hallucination check)."""
    verified: list[Evidence] = []
    for ev in ev_list:
        quote = ev.quote
        if not quote:
            continue
        # 1. Exact offset match
        if 0 <= ev.start <= ev.end <= len(source_text) and source_text[ev.start : ev.end] == quote:
            verified.append(Evidence(doc_id=brief_id, start=ev.start, end=ev.end, quote=quote))
            continue
        # 2. Quote exists near claimed offset or elsewhere in source text -> snap offsets
        window_start = max(0, ev.start - 40)
        window_end = min(len(source_text), ev.end + 40)
        near_idx = source_text.find(quote, window_start, window_end)
        idx = near_idx if near_idx != -1 else source_text.find(quote)
        if idx != -1:
            verified.append(
                Evidence(doc_id=brief_id, start=idx, end=idx + len(quote), quote=quote)
            )
    return verified


def _convert_item(brief_id: str, item: _RawLLMRequirement, source_text: str) -> Requirement:
    """Convert raw parsed LLM item into a validated Requirement with grounded evidence."""
    typed_value: Any = item.value
    if item.type == RequirementType.DISCLOSURE:
        if not isinstance(item.value, dict):
            raise ValueError("DISCLOSURE value must be an object")
        typed_value = DisclosureValue.model_validate(item.value)
    elif item.type == RequirementType.DELIVERABLE:
        if not isinstance(item.value, dict):
            raise ValueError("DELIVERABLE value must be an object")
        typed_value = DeliverableValue.model_validate(item.value)
    elif item.type == RequirementType.DEADLINE:
        if isinstance(item.value, str):
            typed_value = normalize_timestamp(item.value)
        elif item.value is not None:
            raise ValueError("DEADLINE value must be an ISO string or null")

    verified_ev = _ground_evidence(brief_id, item.evidence, source_text)
    confidence = item.confidence
    notes = item.notes
    if not verified_ev:
        confidence = min(confidence, _LOW_CONFIDENCE_FALLBACK)
        note_suffix = "Hallucinated or ungrounded evidence quote dropped; confidence lowered."
        notes = f"{notes} {note_suffix}".strip() if notes else note_suffix

    return Requirement(
        id=item.id,
        brief_id=brief_id,
        type=item.type,
        value=typed_value,
        mandatory=item.mandatory,
        forbidden=item.forbidden,
        evidence=verified_ev,
        confidence=confidence,
        ambiguous=item.ambiguous,
        notes=notes,
    )


class LLMExtractor:
    """LLM-backed extractor with Pydantic validation, single repair retry, and rules fallback."""

    def __init__(
        self,
        client: LLMClient,
        fallback: Extractor | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._client = client
        self._fallback = fallback or RulesExtractor()
        self._timeout = timeout

    def _parse_and_validate(
        self, brief_id: str, raw_response: str, source_text: str
    ) -> list[Requirement]:
        cleaned = strip_markdown_fences(raw_response)
        data = json.loads(cleaned)
        payload = _LLMExtractionPayload.model_validate(data)
        return [_convert_item(brief_id, item, source_text) for item in payload.requirements]

    def extract(self, brief_id: str, text: str) -> ExtractionResult:
        """Extract requirements via LLM, repairing once on bad JSON/schema or falling back."""
        prompt = _build_extraction_prompt(brief_id, text)
        try:
            raw_output = self._client.complete(prompt, timeout=self._timeout)
        except (LLMError, TimeoutError) as exc:
            return self._fallback_result(brief_id, text, f"LLM client error: {exc}")

        try:
            reqs = self._parse_and_validate(brief_id, raw_output, text)
            return ExtractionResult(
                requirements=reqs,
                extractor_mode="llm",
                degraded=False,
                errors=[],
            )
        except (json.JSONDecodeError, ValidationError, ValueError) as first_err:
            # Retry ONCE with a repair prompt
            repair_prompt = _build_repair_prompt(brief_id, raw_output, str(first_err))
            try:
                repaired_output = self._client.complete(repair_prompt, timeout=self._timeout)
                reqs = self._parse_and_validate(brief_id, repaired_output, text)
                return ExtractionResult(
                    requirements=reqs,
                    extractor_mode="llm",
                    degraded=False,
                    errors=[],
                )
            except (LLMError, TimeoutError, json.JSONDecodeError, ValidationError, ValueError) as second_err:
                return self._fallback_result(
                    brief_id,
                    text,
                    f"LLM output invalid after repair retry: {second_err}",
                )

    def _fallback_result(self, brief_id: str, text: str, error_msg: str) -> ExtractionResult:
        fb = self._fallback.extract(brief_id, text)
        return ExtractionResult(
            requirements=fb.requirements,
            extractor_mode="llm_fallback_rules",
            degraded=True,
            errors=[error_msg],
        )

