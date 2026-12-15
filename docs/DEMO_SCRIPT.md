# Live Demo Script (2–3 Minutes)

## 1. Run the Offline Test Suite & Coverage (30s)
```bash
pytest --cov=briefcheck --cov-report=term-missing
```
* Point out all 36 tests pass offline with 95% coverage across `src/briefcheck/`, covering compliant, noncompliant, ambiguous, conflict, malformed LLM output, HTTP 429/500/timeout fallback, and `EXPECTED.md` oracle checks.

## 2. Run the CLI Pipeline (20s)
```bash
python -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/
```
* Show summary line: `PASS=35 VIOLATION=4 UNKNOWN=6 CONFLICT=1` and the generated `out/report.json` + `out/dashboard.html`.

## 3. Walk Through `out/dashboard.html` (90s)
1. **Top Tiles & Semantics Callout**: Highlight separate `VIOLATION` vs. `UNKNOWN` counts and non-color-only icon+text badges (`✓ PASS`, `✕ VIOLATION`, `? UNKNOWN`, `⚡ CONFLICT`).
2. **B1 (`P1` vs. `P2`)**: Expand `<details>` on `P2` to show exact brief quote `B1 [...]` + full caption confirming `MISSING_DISCLOSURE` (`VIOLATION`).
3. **B2 (`CONFLICT` + `P3` vs. `P4`)**:
   * Show brief-level `CONFLICT` citing *both* main body (`2026-11-15`) and `Amendment` (`2026-11-22`).
   * Show `P3` (Nov 18) → `UNKNOWN (BLOCKED_BY_CONFLICT)` vs. `P4` (Nov 25) → `VIOLATION (LATE_POST)` because it is late under *every* reading.
4. **B3 (`P5` vs. `P6`)**: Show vague disclosure rule (`ambiguous=True`), `P5` passing conservatively with `#ad`, and `P6` (`has_media_disclosure_label=null`) safely held as `UNKNOWN (POSSIBLE_MEDIA_DISCLOSURE)`.
5. **B4 (`P7` vs. `P8`) & B5 (`P9` vs. `P10`)**: Show `P8` (`posted_at=null` → `UNKNOWN / NO_TIMESTAMP`), `P10` (`caption_truncated=true` → `UNKNOWN / TRUNCATED_CAPTION`), and `B5` brief-level `VIOLATION (COUNT_SHORTFALL)` (1 of 2 reels delivered after `Campaign Status: ENDED`).

## 4. Highlight Resilience / Fallback (30s)
* Show `tests/test_malformed_llm_output.py` (repair retry + hallucinated quote dropped lowering confidence `< 0.6`) and `tests/test_api_failure.py` (exponential backoff on 429/500/timeout + fallback to rules with `degraded=True` and zero false `VIOLATION`s), or trigger the mock failure toggle in `streamlit run explorer/app.py`.

