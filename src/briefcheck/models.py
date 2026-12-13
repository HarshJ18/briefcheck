"""Pydantic v2 domain models, enums, and reason codes for briefcheck."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator


class RequirementType(str, Enum):
    """Supported categories of brief compliance requirements."""

    HASHTAG = "HASHTAG"
    DISCLOSURE = "DISCLOSURE"
    DELIVERABLE = "DELIVERABLE"
    DEADLINE = "DEADLINE"


class Verdict(str, Enum):
    """Four-valued compliance verdict distinguishing UNKNOWN from VIOLATION."""

    PASS = "PASS"
    VIOLATION = "VIOLATION"
    UNKNOWN = "UNKNOWN"
    CONFLICT = "CONFLICT"


class ReasonCode(str, Enum):
    """Fixed vocabulary of machine-readable verdict reasons."""

    PASS_SATISFIED = "PASS_SATISFIED"
    MISSING_HASHTAG = "MISSING_HASHTAG"
    FORBIDDEN_HASHTAG = "FORBIDDEN_HASHTAG"
    MISSING_DISCLOSURE = "MISSING_DISCLOSURE"
    DISCLOSURE_PLACEMENT_VIOLATION = "DISCLOSURE_PLACEMENT_VIOLATION"
    LATE_POST = "LATE_POST"
    COUNT_SHORTFALL = "COUNT_SHORTFALL"
    TRUNCATED_CAPTION = "TRUNCATED_CAPTION"
    NO_TIMESTAMP = "NO_TIMESTAMP"
    AMBIGUOUS_REQUIREMENT = "AMBIGUOUS_REQUIREMENT"
    POSSIBLE_MEDIA_DISCLOSURE = "POSSIBLE_MEDIA_DISCLOSURE"
    LOW_CONFIDENCE_EXTRACTION = "LOW_CONFIDENCE_EXTRACTION"
    EXTRACTION_DEGRADED = "EXTRACTION_DEGRADED"
    DELIVERABLE_WINDOW_OPEN = "DELIVERABLE_WINDOW_OPEN"
    CONFLICTING_DEADLINES = "CONFLICTING_DEADLINES"
    CONFLICTING_HASHTAGS = "CONFLICTING_HASHTAGS"
    CONFLICTING_DELIVERABLES = "CONFLICTING_DELIVERABLES"
    CONFLICTING_DISCLOSURES = "CONFLICTING_DISCLOSURES"
    BLOCKED_BY_CONFLICT = "BLOCKED_BY_CONFLICT"


class Evidence(BaseModel):
    """Exact character-span citation into a source brief or post caption."""

    doc_id: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    quote: str

    @model_validator(mode="after")
    def _validate_span_order(self) -> Evidence:
        if self.end < self.start:
            raise ValueError(f"Evidence end ({self.end}) must be >= start ({self.start})")
        return self


class FieldRef(BaseModel):
    """Structured field citation on a PostRecord when evidence is non-textual."""

    post_id: str
    field: str
    value: Any = None


class DisclosureValue(BaseModel):
    """Structured disclosure obligation extracted from a brief."""

    accepted_tags: list[str] = Field(default_factory=list)
    placement: Literal["caption_start", "anywhere", "unspecified"] = "unspecified"
    wording_rule: str | None = None


class DeliverableValue(BaseModel):
    """Structured deliverable count and format obligation."""

    format: str
    count: int = Field(ge=1)
    platform: str
    period_ended: bool = False


RequirementValue = str | DisclosureValue | DeliverableValue | AwareDatetime | None


class Requirement(BaseModel):
    """A single normalized obligation extracted from a campaign brief."""

    id: str
    brief_id: str
    type: RequirementType
    value: RequirementValue
    mandatory: bool = True
    forbidden: bool = False
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    ambiguous: bool = False
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_value_for_type(self) -> Requirement:
        """Enforce type-specific payload invariants so downstream checks stay deterministic."""
        if self.type == RequirementType.HASHTAG:
            if not isinstance(self.value, str) or not self.value.strip():
                raise ValueError("HASHTAG requirement value must be a non-empty string")
            self.value = self.value.strip().lstrip("#").lower()
        elif self.type == RequirementType.DISCLOSURE:
            if not isinstance(self.value, DisclosureValue):
                raise ValueError("DISCLOSURE requirement value must be a DisclosureValue")
        elif self.type == RequirementType.DELIVERABLE:
            if not isinstance(self.value, DeliverableValue):
                raise ValueError("DELIVERABLE requirement value must be a DeliverableValue")
        elif self.type == RequirementType.DEADLINE:
            if self.value is None:
                # An unparseable/vague deadline (e.g. 'post soon') must be marked ambiguous.
                self.ambiguous = True
            elif isinstance(self.value, str):
                cleaned = f"{self.value[:-1]}+00:00" if self.value.endswith("Z") else self.value
                parsed_dt = datetime.fromisoformat(cleaned)
                if parsed_dt.tzinfo is None:
                    raise ValueError("DEADLINE requirement datetime must include a timezone")
                self.value = parsed_dt
            elif isinstance(self.value, datetime):
                if self.value.tzinfo is None:
                    raise ValueError("DEADLINE requirement datetime must include a timezone")
            else:
                raise ValueError("DEADLINE requirement value must be an aware datetime or None")
        return self


class RawPost(BaseModel):
    """Raw post payload loaded from JSON prior to normalization."""

    post_id: str
    brief_id: str
    creator: str
    platform: str
    format: str
    caption: str
    caption_truncated: bool = False
    posted_at: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    has_media_disclosure_label: bool | None = None


class PostRecord(BaseModel):
    """Normalized creator post ready for deterministic compliance evaluation."""

    post_id: str
    brief_id: str
    creator: str
    platform: str
    format: str
    caption: str
    caption_truncated: bool = False
    posted_at: AwareDatetime | None = None
    hashtags: list[str] = Field(default_factory=list)
    has_media_disclosure_label: bool | None = None


class Finding(BaseModel):
    """Compliance evaluation result linking brief requirements to post evidence."""

    brief_id: str
    post_id: str | None = None
    requirement_ids: list[str] = Field(default_factory=list)
    verdict: Verdict
    reason_code: ReasonCode
    explanation: str
    requirement_evidence: list[Evidence] = Field(default_factory=list)
    post_evidence: list[Evidence | FieldRef] = Field(default_factory=list)


class RunReport(BaseModel):
    """Top-level serializable audit output exported as JSON and HTML."""

    run_id: str
    generated_at: AwareDatetime
    extractor_mode: Literal["rules", "llm", "llm_fallback_rules"]
    degraded: bool = False
    errors: list[str] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    summary: dict[str, int] = Field(default_factory=dict)

