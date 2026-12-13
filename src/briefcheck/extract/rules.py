"""Deterministic regex and section-based requirement extractor."""

from __future__ import annotations

import re
from datetime import datetime, timezone, tzinfo
from zoneinfo import ZoneInfo

from briefcheck.extract.base import ExtractionResult
from briefcheck.models import (
    DeliverableValue,
    DisclosureValue,
    Evidence,
    Requirement,
    RequirementType,
)

IST = ZoneInfo("Asia/Kolkata")

_AMENDMENT_HEADER_RE = re.compile(r"(?im)^\s*amendment\b.*$")
_LINE_RE = re.compile(
    r"(?im)^(?P<label>required\s+hashtags|prohibited\s+hashtags|forbidden\s+hashtags"
    r"|disclosure|deliverables|deadline)\s*:\s*(?P<body>.+?)\s*$"
)
_CAMPAIGN_ENDED_RE = re.compile(
    r"(?i)\b(?:campaign\s+status\s*:\s*ended|brief\s+period\s+ended\s*:\s*true"
    r"|period\s+has\s+formally\s+ended)\b"
)
_HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")
_DELIVERABLE_RE = re.compile(
    r"(?i)(\d+)\s+(instagram|youtube|tiktok|x|twitter|linkedin)\s+"
    r"(reels?|stories|story|static\s+posts?|posts?|videos?|shorts?)"
)
_DATETIME_RE = re.compile(
    r"(?i)(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?:[T\s](?P<time>\d{2}:\d{2}(?::\d{2})?))?"
    r"(?:\s*(?P<tz>IST|UTC|Z|Asia/Kolkata|[+-]\d{2}:?\d{2}))?"
)

_FORMAT_ALIASES: dict[str, str] = {
    "reel": "reel",
    "reels": "reel",
    "story": "story",
    "stories": "story",
    "static post": "static",
    "static posts": "static",
    "post": "static",
    "posts": "static",
    "video": "video",
    "videos": "video",
    "short": "short",
    "shorts": "short",
}


def _parse_tz(tz_token: str | None) -> tuple[tzinfo, bool]:
    """Return (tzinfo, is_explicit) defaulting to Asia/Kolkata if omitted."""
    if not tz_token:
        return IST, False
    token = tz_token.strip().upper()
    if token in {"IST", "ASIA/KOLKATA"}:
        return IST, True
    if token in {"UTC", "Z"}:
        return timezone.utc, True
    # Numeric offset like +05:30 or +0530
    digits = token.replace(":", "")
    sign = 1 if digits[0] == "+" else -1
    hours = int(digits[1:3])
    minutes = int(digits[3:5])
    from datetime import timedelta

    return timezone(sign * timedelta(hours=hours, minutes=minutes)), True


def _normalize_format(raw_format: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw_format.strip().lower())
    return _FORMAT_ALIASES.get(cleaned, cleaned.rstrip("s"))


def _parse_disclosure(body: str) -> tuple[DisclosureValue, bool, str | None]:
    """Parse disclosure line into (DisclosureValue, ambiguous, notes)."""
    lowered = body.lower()

    if "start of the caption" in lowered or "first 125" in lowered or "beginning" in lowered:
        placement = "caption_start"
    elif "anywhere" in lowered:
        placement = "anywhere"
    else:
        placement = "unspecified"

    accepted_tags: list[str] = []
    for m in _HASHTAG_RE.finditer(body):
        tag = f"#{m.group(1).lower()}"
        if tag not in accepted_tags:
            accepted_tags.append(tag)
    if "paid partnership" in lowered and "paid partnership" not in accepted_tags:
        accepted_tags.append("paid partnership")

    # Vague / unspecific disclosure wording (e.g. "disclose the partnership clearly")
    if not accepted_tags:
        return (
            DisclosureValue(
                accepted_tags=["#ad", "#sponsored", "paid partnership"],
                placement=placement,
                wording_rule=body.strip(),
            ),
            True,
            "Disclosure wording is vague; no explicit required tags specified.",
        )

    return (
        DisclosureValue(
            accepted_tags=accepted_tags,
            placement=placement,
            wording_rule=body.strip(),
        ),
        False,
        None,
    )


def _parse_deadline(body: str) -> tuple[datetime | None, bool, str | None]:
    """Parse deadline text into (aware datetime or None, ambiguous, notes)."""
    match = _DATETIME_RE.search(body)
    if not match:
        return None, True, f"Unparseable or vague deadline wording: {body.strip()!r}"

    date_part = match.group("date")
    time_part = match.group("time") or "23:59:00"
    if len(time_part) == 5:
        time_part = f"{time_part}:00"

    tz_obj, explicit_tz = _parse_tz(match.group("tz"))
    naive_dt = datetime.fromisoformat(f"{date_part}T{time_part}")
    aware_dt = naive_dt.replace(tzinfo=tz_obj)

    if not explicit_tz:
        return (
            aware_dt,
            True,
            "Deadline lacked an explicit timezone; defaulted to Asia/Kolkata and marked ambiguous.",
        )
    return aware_dt, False, None


class RulesExtractor:
    """Deterministic regex/section-based extractor with exact character-span evidence."""

    def extract(self, brief_id: str, text: str) -> ExtractionResult:
        """Extract HASHTAG, DISCLOSURE, DELIVERABLE, and DEADLINE requirements."""
        requirements: list[Requirement] = []
        amendment_match = _AMENDMENT_HEADER_RE.search(text)
        amendment_start = amendment_match.start() if amendment_match else None
        brief_period_ended = bool(_CAMPAIGN_ENDED_RE.search(text))

        counter = 0

        def next_id() -> str:
            nonlocal counter
            counter += 1
            return f"{brief_id}-R{counter:02d}"

        for line_match in _LINE_RE.finditer(text):
            label = re.sub(r"\s+", " ", line_match.group("label").strip().lower())
            body = line_match.group("body").strip()
            in_amendment = amendment_start is not None and line_match.start() >= amendment_start
            section_note = "Extracted from Amendment section." if in_amendment else None

            ev = Evidence(
                doc_id=brief_id,
                start=line_match.start(),
                end=line_match.end(),
                quote=text[line_match.start() : line_match.end()],
            )

            if label in {"required hashtags", "prohibited hashtags", "forbidden hashtags"}:
                forbidden = label != "required hashtags"
                tags = [m.group(1).lower() for m in _HASHTAG_RE.finditer(body)]
                for tag in tags:
                    requirements.append(
                        Requirement(
                            id=next_id(),
                            brief_id=brief_id,
                            type=RequirementType.HASHTAG,
                            value=tag,
                            mandatory=not forbidden,
                            forbidden=forbidden,
                            evidence=[ev],
                            confidence=1.0,
                            ambiguous=False,
                            notes=section_note,
                        )
                    )

            elif label == "disclosure":
                disc_val, ambiguous, disc_note = _parse_disclosure(body)
                notes = " ".join(p for p in [section_note, disc_note] if p) or None
                requirements.append(
                    Requirement(
                        id=next_id(),
                        brief_id=brief_id,
                        type=RequirementType.DISCLOSURE,
                        value=disc_val,
                        mandatory=True,
                        evidence=[ev],
                        confidence=0.85 if ambiguous else 1.0,
                        ambiguous=ambiguous,
                        notes=notes,
                    )
                )

            elif label == "deliverables":
                deliv_match = _DELIVERABLE_RE.search(body)
                if deliv_match:
                    count = int(deliv_match.group(1))
                    platform = deliv_match.group(2).lower()
                    fmt = _normalize_format(deliv_match.group(3))
                    line_ended = bool(_CAMPAIGN_ENDED_RE.search(body))
                    requirements.append(
                        Requirement(
                            id=next_id(),
                            brief_id=brief_id,
                            type=RequirementType.DELIVERABLE,
                            value=DeliverableValue(
                                format=fmt,
                                count=count,
                                platform=platform,
                                period_ended=line_ended or brief_period_ended,
                            ),
                            mandatory=True,
                            evidence=[ev],
                            confidence=1.0,
                            ambiguous=False,
                            notes=section_note,
                        )
                    )

            elif label == "deadline":
                dt_val, ambiguous, dt_note = _parse_deadline(body)
                notes = " ".join(p for p in [section_note, dt_note] if p) or None
                requirements.append(
                    Requirement(
                        id=next_id(),
                        brief_id=brief_id,
                        type=RequirementType.DEADLINE,
                        value=dt_val,
                        mandatory=True,
                        evidence=[ev],
                        confidence=0.85 if ambiguous else 1.0,
                        ambiguous=ambiguous,
                        notes=notes,
                    )
                )

        return ExtractionResult(
            requirements=requirements,
            extractor_mode="rules",
            degraded=False,
            errors=[],
        )

