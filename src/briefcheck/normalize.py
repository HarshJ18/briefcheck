"""Normalize raw social posts into PostRecord instances and detect text cues."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from briefcheck.models import Evidence, PostRecord, RawPost

IST = ZoneInfo("Asia/Kolkata")
CAPTION_START_CHAR_LIMIT = 125
_INLINE_HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")


def normalize_hashtags(caption: str, explicit_hashtags: list[str]) -> list[str]:
    """Return deduplicated lowercase hashtags (without '#') from explicit + caption text."""
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(raw_tag: str) -> None:
        cleaned = raw_tag.strip().lstrip("#").lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)

    for tag in explicit_hashtags:
        _add(tag)
    for match in _INLINE_HASHTAG_RE.finditer(caption):
        _add(match.group(1))
    return ordered


def normalize_timestamp(raw_ts: str | None) -> datetime | None:
    """Parse ISO timestamp string into a timezone-aware datetime (default Asia/Kolkata)."""
    if raw_ts is None:
        return None
    cleaned = raw_ts.strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt


def normalize_post(raw: RawPost | dict) -> PostRecord:
    """Convert a RawPost or raw JSON dict into a normalized PostRecord."""
    parsed = raw if isinstance(raw, RawPost) else RawPost.model_validate(raw)
    return PostRecord(
        post_id=parsed.post_id.strip(),
        brief_id=parsed.brief_id.strip(),
        creator=parsed.creator.strip().lstrip("@").lower(),
        platform=parsed.platform.strip().lower(),
        format=parsed.format.strip().lower(),
        caption=parsed.caption,
        caption_truncated=parsed.caption_truncated,
        posted_at=normalize_timestamp(parsed.posted_at),
        hashtags=normalize_hashtags(parsed.caption, parsed.hashtags),
        has_media_disclosure_label=parsed.has_media_disclosure_label,
    )


def detect_caption_disclosure(
    post_id: str, caption: str, accepted_tags: list[str]
) -> tuple[bool, bool, Evidence | None]:
    """Detect whether an accepted disclosure tag/phrase appears in the caption.

    Returns (found_anywhere, found_at_start, evidence_or_none).
    Word boundaries prevent false positives such as '#ad' matching '#adventure'.
    """
    if not caption:
        return False, False, None

    for tag in accepted_tags:
        needle = tag.strip().lower()
        if not needle:
            continue
        pattern = re.compile(rf"(?i)(?<!\w){re.escape(needle)}(?!\w)")
        match = pattern.search(caption)
        if match:
            ev = Evidence(
                doc_id=post_id,
                start=match.start(),
                end=match.end(),
                quote=caption[match.start() : match.end()],
            )
            at_start = match.start() < CAPTION_START_CHAR_LIMIT
            return True, at_start, ev

    return False, False, None

