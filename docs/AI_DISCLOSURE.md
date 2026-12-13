# AI Tool Disclosure

## Tool Used
* **Google Antigravity** (agentic coding assistant)

## What AI Generated
* Initial project layout (`pyproject.toml`, `Makefile`), Pydantic v2 data models (`src/briefcheck/models.py`), and the 5 synthetic briefs (`B1.txt`–`B5.txt`) and 10 synthetic posts (`posts.json`).
* Implementations of `RulesExtractor`, `LLMExtractor`, `MockLLMClient`, `HttpLLMClient`, `normalize.py`, `compare.py`, `report.py` (HTML/CSS dashboard template), and `cli.py`.
* Unit, failure-mode, and end-to-end oracle tests under `tests/`.
* Initial drafts of `README.md` and `docs/`.

## What Was Reviewed, Caught & Modified
* **Verdict semantics & oracle alignment**: Reviewed every `(brief, post)` pair in `data/EXPECTED.md` against the verdict decision table—specifically verifying `B2` (`P3` blocked by conflict vs. `P4` late under every reading), `B3` (`P5` conservative pass vs. `P6` `POSSIBLE_MEDIA_DISCLOSURE`), and `B5` (`P10` truncated static post triggering `TRUNCATED_CAPTION` while `B5` deliverable count triggers `COUNT_SHORTFALL` because `Campaign Status: ENDED`).
* **JSON round-trip union ordering bug**: End-to-end testing revealed that `RunReport.model_validate_json` initially parsed `DEADLINE` ISO strings as `str` because `str` preceded `AwareDatetime` in the `RequirementValue` union. Updated `models.py` to parse and validate timezone-aware ISO datetime strings on `DEADLINE` requirements.
* **Offline deterministic verification**: Verified all 36 tests pass offline using `MockLLMClient` and `httpx.MockTransport` with zero network calls or hard-coded secrets.

