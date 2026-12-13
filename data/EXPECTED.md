# Expected Compliance Verdicts (End-to-End Oracle)

This file defines the expected per-post and brief-level verdicts for the synthetic dataset (`B1`–`B5`, `P1`–`P10`). `tests/test_end_to_end.py` parses the tables below as its oracle.

## Post Verdicts

Overall post verdict precedence: `VIOLATION > UNKNOWN > PASS`.

| Post ID | Brief ID | Expected Overall Verdict | Key Reason Code | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| P1 | B1 | PASS | PASS_SATISFIED | Full caption includes `#ad` at start, `#LumenGlow`, `#LumenSkincare`, posted before `2026-11-20 23:59 IST`. |
| P2 | B1 | VIOLATION | MISSING_DISCLOSURE | Full caption (`caption_truncated=false`) omits `#ad`/`#sponsored` and `has_media_disclosure_label=false`. |
| P3 | B2 | UNKNOWN | BLOCKED_BY_CONFLICT | Posted `2026-11-18` (between conflicting deadlines `2026-11-15` and `2026-11-22`); cannot adjudicate until conflict is resolved. |
| P4 | B2 | VIOLATION | LATE_POST | Posted `2026-11-25`, which is late under **every** reading of the conflicting deadlines (`2026-11-15` and `2026-11-22`). |
| P5 | B3 | PASS | PASS_SATISFIED | Disclosure requirement is vague (`ambiguous=true`), but standard `#ad` in full caption with `has_media_disclosure_label=true` satisfies it conservatively (noted in explanation). |
| P6 | B3 | UNKNOWN | POSSIBLE_MEDIA_DISCLOSURE | No visible disclosure in caption, vague disclosure rule, and `has_media_disclosure_label=null` (cannot rule out platform toggle or spoken disclosure). |
| P7 | B4 | VIOLATION | LATE_POST | Hashtags and disclosure pass, but `posted_at` (`2026-11-19 09:15 IST`) is after `2026-11-18 18:00 IST`. |
| P8 | B4 | UNKNOWN | NO_TIMESTAMP | Hashtags and disclosure pass, but `posted_at` is `null` — missing timestamp never becomes a `VIOLATION`. |
| P9 | B5 | PASS | PASS_SATISFIED | Compliant Instagram Reel with `#ad`, `#AeroHydrate`, `#HydrateSmart`, posted before deadline. |
| P10 | B5 | UNKNOWN | TRUNCATED_CAPTION | Static post with `caption_truncated=true` and missing visible `#ad`/hashtags; missing text in truncated preview is `UNKNOWN`. |

## Brief-Level Verdicts

| Brief ID | Check | Expected Verdict | Reason Code | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| B1 | DELIVERABLE | PASS | PASS_SATISFIED | 2 Instagram Reels delivered (`P1`, `P2`) out of 2 required. |
| B2 | CONFLICT | CONFLICT | CONFLICTING_DEADLINES | Main body specifies `2026-11-15 23:59 IST` while Amendment specifies `2026-11-22 23:59 IST`; both evidence spans cited. |
| B2 | DELIVERABLE | PASS | PASS_SATISFIED | 2 Instagram Static Posts delivered (`P3`, `P4`) out of 2 required. |
| B3 | DELIVERABLE | PASS | PASS_SATISFIED | 2 Instagram Reels delivered (`P5`, `P6`) out of 2 required. |
| B4 | DELIVERABLE | PASS | PASS_SATISFIED | 2 Instagram Reels delivered (`P7`, `P8`) out of 2 required. |
| B5 | DELIVERABLE | VIOLATION | COUNT_SHORTFALL | Campaign status is explicitly `ENDED`; only 1 Instagram Reel (`P9`) delivered (`P10` is `static`), falling short of 2 required. |

