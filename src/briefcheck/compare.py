"""Deterministic compliance comparator: Requirements x Posts -> Findings.

Verdict semantics:
- VIOLATION requires positive proof of non-compliance (e.g. full caption missing tag,
  timestamp strictly after deadline, or deliverable count shortfall after period end).
- UNKNOWN is emitted whenever compliance cannot be proven either way (truncated
  caption, missing timestamp, ambiguous requirement, possible unverified media
  disclosure, low-confidence extraction, degraded extraction, or blocked by conflict).
- CONFLICT is emitted at the brief level citing both contradicting spans; posts
  evaluated against conflicting requirements become UNKNOWN (BLOCKED_BY_CONFLICT)
  unless a violation holds under EVERY reading of the conflict.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone

from briefcheck.models import (
    DeliverableValue,
    DisclosureValue,
    Evidence,
    FieldRef,
    Finding,
    PostRecord,
    ReasonCode,
    Requirement,
    RequirementType,
    Verdict,
)
from briefcheck.normalize import detect_caption_disclosure

DEFAULT_CONFIDENCE_THRESHOLD = 0.6


def _apply_degraded_gate(
    finding: Finding, *, degraded: bool, req_confidence: float, threshold: float
) -> Finding:
    """Prevent degraded or low-confidence extractions from producing VIOLATIONs."""
    if req_confidence < threshold:
        return Finding(
            brief_id=finding.brief_id,
            post_id=finding.post_id,
            requirement_ids=finding.requirement_ids,
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.LOW_CONFIDENCE_EXTRACTION,
            explanation=(
                f"Downgraded to UNKNOWN because requirement confidence ({req_confidence:.2f}) "
                f"is below threshold ({threshold:.2f})."
            ),
            requirement_evidence=finding.requirement_evidence,
            post_evidence=finding.post_evidence,
        )
    if degraded and finding.verdict == Verdict.VIOLATION:
        return Finding(
            brief_id=finding.brief_id,
            post_id=finding.post_id,
            requirement_ids=finding.requirement_ids,
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.EXTRACTION_DEGRADED,
            explanation=(
                "Potential violation downgraded to UNKNOWN because extraction ran in "
                "degraded fallback mode; manual verification required."
            ),
            requirement_evidence=finding.requirement_evidence,
            post_evidence=finding.post_evidence,
        )
    return finding


def _collect_evidence(reqs: list[Requirement]) -> list[Evidence]:
    return [ev for r in reqs for ev in r.evidence]


def _detect_conflicts(
    brief_id: str, reqs: list[Requirement]
) -> tuple[list[Finding], dict[str, tuple[ReasonCode, list[Requirement]]]]:
    """Detect intra-brief contradictions and return (conflict_findings, conflicted_req_map)."""
    findings: list[Finding] = []
    conflict_groups: dict[str, tuple[ReasonCode, list[Requirement]]] = {}

    # 1. Conflicting deadlines
    deadlines = [r for r in reqs if r.type == RequirementType.DEADLINE and r.value is not None]
    distinct_instants = {
        r.value.astimezone(timezone.utc) for r in deadlines if isinstance(r.value, datetime)
    }
    if len(distinct_instants) > 1:
        findings.append(
            Finding(
                brief_id=brief_id,
                post_id=None,
                requirement_ids=[r.id for r in deadlines],
                verdict=Verdict.CONFLICT,
                reason_code=ReasonCode.CONFLICTING_DEADLINES,
                explanation=(
                    "Brief specifies conflicting deadlines across clauses/amendments: "
                    + ", ".join(r.value.isoformat() for r in deadlines if isinstance(r.value, datetime))
                ),
                requirement_evidence=_collect_evidence(deadlines),
                post_evidence=[],
            )
        )
        for r in deadlines:
            conflict_groups[r.id] = (ReasonCode.CONFLICTING_DEADLINES, deadlines)

    # 2. Conflicting hashtags (same tag both required and forbidden)
    hashtags_by_tag: dict[str, list[Requirement]] = defaultdict(list)
    for r in reqs:
        if r.type == RequirementType.HASHTAG and isinstance(r.value, str):
            hashtags_by_tag[r.value].append(r)
    for tag, tag_reqs in hashtags_by_tag.items():
        has_req = any(not r.forbidden for r in tag_reqs)
        has_forb = any(r.forbidden for r in tag_reqs)
        if has_req and has_forb:
            findings.append(
                Finding(
                    brief_id=brief_id,
                    post_id=None,
                    requirement_ids=[r.id for r in tag_reqs],
                    verdict=Verdict.CONFLICT,
                    reason_code=ReasonCode.CONFLICTING_HASHTAGS,
                    explanation=f"Hashtag '#{tag}' is both required and forbidden in the same brief.",
                    requirement_evidence=_collect_evidence(tag_reqs),
                    post_evidence=[],
                )
            )
            for r in tag_reqs:
                conflict_groups[r.id] = (ReasonCode.CONFLICTING_HASHTAGS, tag_reqs)

    # 3. Conflicting deliverables (same platform+format, different counts)
    delivs_by_key: dict[tuple[str, str], list[Requirement]] = defaultdict(list)
    for r in reqs:
        if r.type == RequirementType.DELIVERABLE and isinstance(r.value, DeliverableValue):
            delivs_by_key[(r.value.platform, r.value.format)].append(r)
    for (platform, fmt), d_reqs in delivs_by_key.items():
        counts = {r.value.count for r in d_reqs if isinstance(r.value, DeliverableValue)}
        if len(counts) > 1:
            findings.append(
                Finding(
                    brief_id=brief_id,
                    post_id=None,
                    requirement_ids=[r.id for r in d_reqs],
                    verdict=Verdict.CONFLICT,
                    reason_code=ReasonCode.CONFLICTING_DELIVERABLES,
                    explanation=(
                        f"Conflicting deliverable counts for {platform} {fmt}: "
                        f"{sorted(counts)}."
                    ),
                    requirement_evidence=_collect_evidence(d_reqs),
                    post_evidence=[],
                )
            )
            for r in d_reqs:
                conflict_groups[r.id] = (ReasonCode.CONFLICTING_DELIVERABLES, d_reqs)

    # 4. Conflicting disclosures (incompatible explicit placements or disjoint explicit tags)
    disclosures = [r for r in reqs if r.type == RequirementType.DISCLOSURE]
    if len(disclosures) > 1:
        placements = {
            r.value.placement
            for r in disclosures
            if isinstance(r.value, DisclosureValue) and r.value.placement != "unspecified"
        }
        tag_sets = [
            set(r.value.accepted_tags)
            for r in disclosures
            if isinstance(r.value, DisclosureValue) and r.value.accepted_tags
        ]
        disjoint_tags = len(tag_sets) > 1 and not set.intersection(*tag_sets)
        if len(placements) > 1 or disjoint_tags:
            findings.append(
                Finding(
                    brief_id=brief_id,
                    post_id=None,
                    requirement_ids=[r.id for r in disclosures],
                    verdict=Verdict.CONFLICT,
                    reason_code=ReasonCode.CONFLICTING_DISCLOSURES,
                    explanation="Brief contains contradicting disclosure rules.",
                    requirement_evidence=_collect_evidence(disclosures),
                    post_evidence=[],
                )
            )
            for r in disclosures:
                conflict_groups[r.id] = (ReasonCode.CONFLICTING_DISCLOSURES, disclosures)

    return findings, conflict_groups


def _find_hashtag_evidence(post: PostRecord, tag: str) -> list[Evidence | FieldRef]:
    pattern = re.compile(rf"(?i)#({re.escape(tag)})(?!\w)")
    match = pattern.search(post.caption)
    if match:
        return [
            Evidence(
                doc_id=post.post_id,
                start=match.start(),
                end=match.end(),
                quote=post.caption[match.start() : match.end()],
            )
        ]
    return [FieldRef(post_id=post.post_id, field="hashtags", value=post.hashtags)]


def _evaluate_hashtag(req: Requirement, post: PostRecord) -> Finding:
    tag = str(req.value)
    present = tag in post.hashtags
    if req.forbidden:
        if present:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.VIOLATION,
                reason_code=ReasonCode.FORBIDDEN_HASHTAG,
                explanation=f"Forbidden hashtag '#{tag}' was found on post {post.post_id}.",
                requirement_evidence=req.evidence,
                post_evidence=_find_hashtag_evidence(post, tag),
            )
        if post.caption_truncated:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.UNKNOWN,
                reason_code=ReasonCode.TRUNCATED_CAPTION,
                explanation=(
                    f"Forbidden hashtag '#{tag}' not seen in visible caption, "
                    "but caption is truncated."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[FieldRef(post_id=post.post_id, field="caption_truncated", value=True)],
            )
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation=f"Forbidden hashtag '#{tag}' is absent from full caption.",
            requirement_evidence=req.evidence,
            post_evidence=[FieldRef(post_id=post.post_id, field="hashtags", value=post.hashtags)],
        )

    # Required hashtag
    if present:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation=f"Required hashtag '#{tag}' is present.",
            requirement_evidence=req.evidence,
            post_evidence=_find_hashtag_evidence(post, tag),
        )
    if post.caption_truncated:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.TRUNCATED_CAPTION,
            explanation=(
                f"Required hashtag '#{tag}' was not found in the visible snippet, "
                "but caption_truncated=true prevents concluding a violation."
            ),
            requirement_evidence=req.evidence,
            post_evidence=[FieldRef(post_id=post.post_id, field="caption_truncated", value=True)],
        )
    return Finding(
        brief_id=req.brief_id,
        post_id=post.post_id,
        requirement_ids=[req.id],
        verdict=Verdict.VIOLATION,
        reason_code=ReasonCode.MISSING_HASHTAG,
        explanation=f"Required hashtag '#{tag}' is missing from full non-truncated caption.",
        requirement_evidence=req.evidence,
        post_evidence=[FieldRef(post_id=post.post_id, field="caption", value=post.caption)],
    )


def _evaluate_disclosure(req: Requirement, post: PostRecord) -> Finding:
    assert isinstance(req.value, DisclosureValue)
    found_any, found_start, cap_ev = detect_caption_disclosure(
        post.post_id, post.caption, req.value.accepted_tags
    )

    if req.ambiguous:
        if found_any and cap_ev is not None:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.PASS,
                reason_code=ReasonCode.PASS_SATISFIED,
                explanation=(
                    f"Standard disclosure ({cap_ev.quote!r}) satisfies vague brief disclosure "
                    "requirement conservatively, though brief wording remains marked ambiguous."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[cap_ev],
            )
        if post.caption_truncated:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.UNKNOWN,
                reason_code=ReasonCode.TRUNCATED_CAPTION,
                explanation="Caption is truncated and brief disclosure requirement is ambiguous.",
                requirement_evidence=req.evidence,
                post_evidence=[FieldRef(post_id=post.post_id, field="caption_truncated", value=True)],
            )
        if post.has_media_disclosure_label is True:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.PASS,
                reason_code=ReasonCode.PASS_SATISFIED,
                explanation=(
                    "Native media disclosure label satisfies ambiguous disclosure wording."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[
                    FieldRef(
                        post_id=post.post_id,
                        field="has_media_disclosure_label",
                        value=True,
                    )
                ],
            )
        if post.has_media_disclosure_label is None:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.UNKNOWN,
                reason_code=ReasonCode.POSSIBLE_MEDIA_DISCLOSURE,
                explanation=(
                    "No visible disclosure in caption, brief disclosure wording is ambiguous, "
                    "and has_media_disclosure_label is null (disclosure may exist in media/audio)."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[
                    FieldRef(
                        post_id=post.post_id,
                        field="has_media_disclosure_label",
                        value=None,
                    )
                ],
            )
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.AMBIGUOUS_REQUIREMENT,
            explanation=(
                "Brief disclosure wording is ambiguous ('disclose clearly'); spoken or visual "
                "disclosure cannot be verified from text alone."
            ),
            requirement_evidence=req.evidence,
            post_evidence=[FieldRef(post_id=post.post_id, field="caption", value=post.caption)],
        )

    # Clear (non-ambiguous) disclosure requirement
    if req.value.placement == "caption_start":
        if found_start and cap_ev is not None:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.PASS,
                reason_code=ReasonCode.PASS_SATISFIED,
                explanation=f"Required disclosure ({cap_ev.quote!r}) appears at caption start.",
                requirement_evidence=req.evidence,
                post_evidence=[cap_ev],
            )
        if found_any and cap_ev is not None and not post.caption_truncated:
            return Finding(
                brief_id=req.brief_id,
                post_id=post.post_id,
                requirement_ids=[req.id],
                verdict=Verdict.VIOLATION,
                reason_code=ReasonCode.DISCLOSURE_PLACEMENT_VIOLATION,
                explanation=(
                    f"Disclosure ({cap_ev.quote!r}) was found at offset {cap_ev.start}, "
                    "violating required caption_start placement."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[cap_ev],
            )
    elif found_any and cap_ev is not None:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation=f"Required disclosure ({cap_ev.quote!r}) found in caption.",
            requirement_evidence=req.evidence,
            post_evidence=[cap_ev],
        )

    if post.caption_truncated:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.TRUNCATED_CAPTION,
            explanation=(
                "Required disclosure not seen in visible snippet, but caption_truncated=true."
            ),
            requirement_evidence=req.evidence,
            post_evidence=[FieldRef(post_id=post.post_id, field="caption_truncated", value=True)],
        )

    if post.has_media_disclosure_label is None:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.POSSIBLE_MEDIA_DISCLOSURE,
            explanation=(
                "No caption disclosure found and has_media_disclosure_label is null; "
                "cannot rule out native media/in-video disclosure."
            ),
            requirement_evidence=req.evidence,
            post_evidence=[
                FieldRef(
                    post_id=post.post_id,
                    field="has_media_disclosure_label",
                    value=None,
                )
            ],
        )

    if post.has_media_disclosure_label is True and req.value.placement == "unspecified":
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation="Native media disclosure label satisfies unspecified placement rule.",
            requirement_evidence=req.evidence,
            post_evidence=[
                FieldRef(post_id=post.post_id, field="has_media_disclosure_label", value=True)
            ],
        )

    return Finding(
        brief_id=req.brief_id,
        post_id=post.post_id,
        requirement_ids=[req.id],
        verdict=Verdict.VIOLATION,
        reason_code=ReasonCode.MISSING_DISCLOSURE,
        explanation=(
            f"Full caption lacks required disclosure ({req.value.accepted_tags}) "
            f"with has_media_disclosure_label={post.has_media_disclosure_label}."
        ),
        requirement_evidence=req.evidence,
        post_evidence=[
            FieldRef(post_id=post.post_id, field="caption", value=post.caption),
            FieldRef(
                post_id=post.post_id,
                field="has_media_disclosure_label",
                value=post.has_media_disclosure_label,
            ),
        ],
    )


def _evaluate_deadline(req: Requirement, post: PostRecord) -> Finding:
    if req.ambiguous or not isinstance(req.value, datetime):
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.AMBIGUOUS_REQUIREMENT,
            explanation="Deadline requirement is ambiguous or lacks an explicit timezone.",
            requirement_evidence=req.evidence,
            post_evidence=[
                FieldRef(
                    post_id=post.post_id,
                    field="posted_at",
                    value=post.posted_at.isoformat() if post.posted_at else None,
                )
            ],
        )
    if post.posted_at is None:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.NO_TIMESTAMP,
            explanation="Post has posted_at=null; missing timestamp cannot be marked VIOLATION.",
            requirement_evidence=req.evidence,
            post_evidence=[FieldRef(post_id=post.post_id, field="posted_at", value=None)],
        )
    if post.posted_at <= req.value:
        return Finding(
            brief_id=req.brief_id,
            post_id=post.post_id,
            requirement_ids=[req.id],
            verdict=Verdict.PASS,
            reason_code=ReasonCode.PASS_SATISFIED,
            explanation=(
                f"Posted at {post.posted_at.isoformat()} on/before deadline "
                f"{req.value.isoformat()}."
            ),
            requirement_evidence=req.evidence,
            post_evidence=[
                FieldRef(post_id=post.post_id, field="posted_at", value=post.posted_at.isoformat())
            ],
        )
    return Finding(
        brief_id=req.brief_id,
        post_id=post.post_id,
        requirement_ids=[req.id],
        verdict=Verdict.VIOLATION,
        reason_code=ReasonCode.LATE_POST,
        explanation=(
            f"Posted at {post.posted_at.isoformat()}, strictly after deadline "
            f"{req.value.isoformat()}."
        ),
        requirement_evidence=req.evidence,
        post_evidence=[
            FieldRef(post_id=post.post_id, field="posted_at", value=post.posted_at.isoformat())
        ],
    )


def _evaluate_conflict_group_for_post(
    conflict_reason: ReasonCode,
    group_reqs: list[Requirement],
    post: PostRecord,
) -> Finding:
    """Evaluate a post against conflicting requirements.

    Emits UNKNOWN (BLOCKED_BY_CONFLICT) unless a violation holds under EVERY
    reading of the conflict, in which case VIOLATION is emitted with that reasoning.
    """
    req_ids = [r.id for r in group_reqs]
    req_ev = _collect_evidence(group_reqs)

    if conflict_reason == ReasonCode.CONFLICTING_DEADLINES:
        deadlines = [r.value for r in group_reqs if isinstance(r.value, datetime)]
        if post.posted_at is not None and deadlines and post.posted_at > max(deadlines):
            return Finding(
                brief_id=post.brief_id,
                post_id=post.post_id,
                requirement_ids=req_ids,
                verdict=Verdict.VIOLATION,
                reason_code=ReasonCode.LATE_POST,
                explanation=(
                    f"Post timestamp {post.posted_at.isoformat()} is after EVERY conflicting "
                    f"deadline ({', '.join(d.isoformat() for d in deadlines)}); "
                    "violation holds under every reading of the conflict."
                ),
                requirement_evidence=req_ev,
                post_evidence=[
                    FieldRef(
                        post_id=post.post_id,
                        field="posted_at",
                        value=post.posted_at.isoformat(),
                    )
                ],
            )
        return Finding(
            brief_id=post.brief_id,
            post_id=post.post_id,
            requirement_ids=req_ids,
            verdict=Verdict.UNKNOWN,
            reason_code=ReasonCode.BLOCKED_BY_CONFLICT,
            explanation=(
                "Cannot adjudicate deadline compliance because brief contains conflicting "
                "deadlines and post does not violate every reading."
            ),
            requirement_evidence=req_ev,
            post_evidence=[
                FieldRef(
                    post_id=post.post_id,
                    field="posted_at",
                    value=post.posted_at.isoformat() if post.posted_at else None,
                )
            ],
        )

    if conflict_reason == ReasonCode.CONFLICTING_DISCLOSURES:
        sub_findings = [_evaluate_disclosure(r, post) for r in group_reqs]
        if sub_findings and all(f.verdict == Verdict.VIOLATION for f in sub_findings):
            return Finding(
                brief_id=post.brief_id,
                post_id=post.post_id,
                requirement_ids=req_ids,
                verdict=Verdict.VIOLATION,
                reason_code=ReasonCode.MISSING_DISCLOSURE,
                explanation="Post violates every reading of the conflicting disclosure rules.",
                requirement_evidence=req_ev,
                post_evidence=sub_findings[0].post_evidence,
            )

    return Finding(
        brief_id=post.brief_id,
        post_id=post.post_id,
        requirement_ids=req_ids,
        verdict=Verdict.UNKNOWN,
        reason_code=ReasonCode.BLOCKED_BY_CONFLICT,
        explanation=f"Evaluation blocked by {conflict_reason.value} in brief {post.brief_id}.",
        requirement_evidence=req_ev,
        post_evidence=[],
    )


def _evaluate_deliverables(
    brief_id: str,
    deliv_reqs: list[Requirement],
    brief_posts: list[PostRecord],
    conflict_groups: dict[str, tuple[ReasonCode, list[Requirement]]],
    *,
    degraded: bool,
    confidence_threshold: float,
) -> list[Finding]:
    findings: list[Finding] = []
    handled_conflict_ids: set[str] = set()

    for req in deliv_reqs:
        if req.id in conflict_groups:
            if req.id in handled_conflict_ids:
                continue
            _, group = conflict_groups[req.id]
            handled_conflict_ids.update(r.id for r in group)
            vals = [r.value for r in group if isinstance(r.value, DeliverableValue)]
            matching = [
                p for p in brief_posts if p.platform == vals[0].platform and p.format == vals[0].format
            ]
            min_count = min(v.count for v in vals)
            all_ended = all(v.period_ended for v in vals)
            if len(matching) < min_count and all_ended:
                raw = Finding(
                    brief_id=brief_id,
                    post_id=None,
                    requirement_ids=[r.id for r in group],
                    verdict=Verdict.VIOLATION,
                    reason_code=ReasonCode.COUNT_SHORTFALL,
                    explanation=(
                        f"Delivered {len(matching)} {vals[0].platform} {vals[0].format}(s), "
                        f"below every conflicting requirement ({[v.count for v in vals]}) "
                        "after period end."
                    ),
                    requirement_evidence=_collect_evidence(group),
                    post_evidence=[
                        FieldRef(
                            post_id="BRIEF_SUMMARY",
                            field="matching_posts",
                            value=[p.post_id for p in matching],
                        )
                    ],
                )
            else:
                raw = Finding(
                    brief_id=brief_id,
                    post_id=None,
                    requirement_ids=[r.id for r in group],
                    verdict=Verdict.UNKNOWN,
                    reason_code=ReasonCode.BLOCKED_BY_CONFLICT,
                    explanation="Deliverable count check blocked by conflicting deliverable clauses.",
                    requirement_evidence=_collect_evidence(group),
                    post_evidence=[],
                )
            min_conf = min(r.confidence for r in group)
            findings.append(
                _apply_degraded_gate(
                    raw, degraded=degraded, req_confidence=min_conf, threshold=confidence_threshold
                )
            )
            continue

        assert isinstance(req.value, DeliverableValue)
        matching = [
            p
            for p in brief_posts
            if p.platform == req.value.platform and p.format == req.value.format
        ]
        delivered = len(matching)
        post_ref = FieldRef(
            post_id="BRIEF_SUMMARY",
            field=f"delivered_{req.value.platform}_{req.value.format}",
            value={"count": delivered, "post_ids": [p.post_id for p in matching]},
        )
        if delivered >= req.value.count:
            raw = Finding(
                brief_id=brief_id,
                post_id=None,
                requirement_ids=[req.id],
                verdict=Verdict.PASS,
                reason_code=ReasonCode.PASS_SATISFIED,
                explanation=(
                    f"Delivered {delivered} {req.value.platform} {req.value.format}(s), "
                    f"meeting contracted {req.value.count}."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[post_ref],
            )
        elif req.value.period_ended:
            raw = Finding(
                brief_id=brief_id,
                post_id=None,
                requirement_ids=[req.id],
                verdict=Verdict.VIOLATION,
                reason_code=ReasonCode.COUNT_SHORTFALL,
                explanation=(
                    f"Delivered {delivered} of {req.value.count} required "
                    f"{req.value.platform} {req.value.format}(s) and campaign period has ended."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[post_ref],
            )
        else:
            raw = Finding(
                brief_id=brief_id,
                post_id=None,
                requirement_ids=[req.id],
                verdict=Verdict.UNKNOWN,
                reason_code=ReasonCode.DELIVERABLE_WINDOW_OPEN,
                explanation=(
                    f"Delivered {delivered} of {req.value.count} required "
                    f"{req.value.platform} {req.value.format}(s), but campaign window is still open."
                ),
                requirement_evidence=req.evidence,
                post_evidence=[post_ref],
            )
        findings.append(
            _apply_degraded_gate(
                raw,
                degraded=degraded,
                req_confidence=req.confidence,
                threshold=confidence_threshold,
            )
        )
    return findings


def compare_brief(
    brief_id: str,
    requirements: list[Requirement],
    posts: list[PostRecord],
    *,
    degraded: bool = False,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> list[Finding]:
    """Compare one brief's requirements against its associated posts."""
    brief_reqs = [r for r in requirements if r.brief_id == brief_id]
    brief_posts = [p for p in posts if p.brief_id == brief_id]

    findings, conflict_groups = _detect_conflicts(brief_id, brief_reqs)
    per_post_reqs = [r for r in brief_reqs if r.type != RequirementType.DELIVERABLE]
    deliv_reqs = [r for r in brief_reqs if r.type == RequirementType.DELIVERABLE]

    for post in brief_posts:
        seen_conflict_groups: set[tuple[str, ...]] = set()
        for req in per_post_reqs:
            if req.id in conflict_groups:
                reason_code, group = conflict_groups[req.id]
                group_key = tuple(r.id for r in group)
                if group_key in seen_conflict_groups:
                    continue
                seen_conflict_groups.add(group_key)
                raw = _evaluate_conflict_group_for_post(reason_code, group, post)
                min_conf = min(r.confidence for r in group)
                findings.append(
                    _apply_degraded_gate(
                        raw,
                        degraded=degraded,
                        req_confidence=min_conf,
                        threshold=confidence_threshold,
                    )
                )
                continue

            if req.type == RequirementType.HASHTAG:
                raw = _evaluate_hashtag(req, post)
            elif req.type == RequirementType.DISCLOSURE:
                raw = _evaluate_disclosure(req, post)
            elif req.type == RequirementType.DEADLINE:
                raw = _evaluate_deadline(req, post)
            else:  # pragma: no cover - exhaustive over RequirementType
                continue

            findings.append(
                _apply_degraded_gate(
                    raw,
                    degraded=degraded,
                    req_confidence=req.confidence,
                    threshold=confidence_threshold,
                )
            )

    findings.extend(
        _evaluate_deliverables(
            brief_id,
            deliv_reqs,
            brief_posts,
            conflict_groups,
            degraded=degraded,
            confidence_threshold=confidence_threshold,
        )
    )
    return findings


def compare_all(
    requirements: list[Requirement],
    posts: list[PostRecord],
    *,
    degraded: bool = False,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> list[Finding]:
    """Compare all briefs present in requirements or posts."""
    brief_ids = sorted({r.brief_id for r in requirements} | {p.brief_id for p in posts})
    all_findings: list[Finding] = []
    for brief_id in brief_ids:
        all_findings.extend(
            compare_brief(
                brief_id,
                requirements,
                posts,
                degraded=degraded,
                confidence_threshold=confidence_threshold,
            )
        )
    return all_findings


def post_overall_verdict(findings: list[Finding], post_id: str) -> Verdict:
    """Aggregate all findings for a single post using VIOLATION > UNKNOWN > PASS."""
    post_verdicts = [f.verdict for f in findings if f.post_id == post_id]
    if Verdict.VIOLATION in post_verdicts:
        return Verdict.VIOLATION
    if Verdict.UNKNOWN in post_verdicts:
        return Verdict.UNKNOWN
    return Verdict.PASS


def summarize_findings(findings: list[Finding]) -> dict[str, int]:
    """Count findings by Verdict label for RunReport.summary."""
    counts = {v.value: 0 for v in Verdict}
    for f in findings:
        counts[f.verdict.value] += 1
    counts["TOTAL"] = len(findings)
    return counts

