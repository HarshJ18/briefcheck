"""Extractor protocol and extraction result container."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field

from briefcheck.models import Requirement


class ExtractionResult(BaseModel):
    """Structured output returned by any Extractor implementation."""

    requirements: list[Requirement] = Field(default_factory=list)
    extractor_mode: Literal["rules", "llm", "llm_fallback_rules"]
    degraded: bool = False
    errors: list[str] = Field(default_factory=list)


class Extractor(Protocol):
    """Protocol implemented by deterministic and LLM-backed brief extractors."""

    def extract(self, brief_id: str, text: str) -> ExtractionResult:
        """Extract compliance requirements with exact source evidence from a brief."""
        ...

