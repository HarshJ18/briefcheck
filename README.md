# BriefCheck

A lightweight, deterministic-first Python 3.11+ tool that extracts influencer campaign obligations from contract briefs, normalizes social post records, and produces an evidence-grounded compliance audit (`report.json` + self-contained `dashboard.html`).

`briefcheck` strictly separates **`UNKNOWN`** (incomplete, truncated, ambiguous, missing-timestamp, or degraded data) from **`VIOLATION`** (positively proven non-compliance), and surfaces intra-brief **`CONFLICT`**s with dual evidence spans rather than silently picking one clause.

---

## Demo & Screenshots

### Animated Walkthrough

![briefcheck Demo Walkthrough](docs/demo.gif)

> Prefer full-resolution video? See **[`docs/demo.mp4`](docs/demo.mp4)** (1280×720 H.264) and the timed presenter guide in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

### Dashboard Previews (`out/dashboard.html`)

**Summary Tiles & `B1` (`P1 PASS` vs. `P2 VIOLATION: MISSING_DISCLOSURE`)**

![briefcheck Compliance Dashboard Overview](docs/dashboard-preview.png)

**Intra-Brief `CONFLICT` (`B2`: `P3` `UNKNOWN / BLOCKED_BY_CONFLICT` vs. `P4` `VIOLATION / LATE_POST`)**

![Intra-Brief Conflict Detection](docs/dashboard-conflicts.png)

**Ended Campaign Shortfall & Truncated Caption (`B5`: `COUNT_SHORTFALL` + `P10 TRUNCATED_CAPTION`)**

![Ended Campaign Deliverable Shortfall](docs/dashboard-shortfall.png)

---

## Setup & Usage

### Prerequisites
- Python **3.11+**

### Installation

```bash
git clone https://github.com/HarshJ18/briefcheck.git
cd briefcheck

# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install editable package with dev tools (pytest, pytest-cov, ruff)
pip install -e ".[dev]"

# Optional: include Streamlit interactive explorer dependencies (explorer/app.py)
pip install -e ".[dev,ui]"
```

### Running the Pipeline

```bash
# Deterministic rules extractor (default) -> writes out/report.json & out/dashboard.html
python -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/

# Deterministic offline LLM mock
python -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/ --extractor llm-mock

# OpenAI-compatible HTTP endpoint (e.g., Ollama)
BRIEFCHECK_LLM_BASE_URL=http://localhost:11434/v1 BRIEFCHECK_LLM_MODEL=llama3.1 \
  python -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/ --extractor llm-http
```

`Makefile` shortcuts are also provided (`make install`, `make test`, `make run`, `make dashboard`, `make lint`), along with an optional interactive Streamlit explorer:

```bash
streamlit run explorer/app.py
```

---

## Architecture & Data Flow

`briefcheck` is structured as a pure-Python, zero-database, zero-webserver compliance pipeline (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full details):

```mermaid
flowchart LR
    Briefs["Briefs B1..B5 (.txt)"] --> ExtSelect{"Extractor Mode"}
    ExtSelect -->|"rules"| Rules["RulesExtractor (Regex + Offsets)"]
    ExtSelect -->|"llm-mock / llm-http"| LLM["LLMExtractor (Schema + Repair Retry)"]
    LLM -->|"Success + Grounded Quotes"| Reqs["Validated Requirements"]
    LLM -->|"Failure / Invalid after Retry"| Fallback["Rules Fallback (degraded=true)"]
    Rules --> Reqs
    Fallback --> Reqs

    Posts["posts.json (10 Synthetic Posts)"] --> Norm["Normalizer (PostRecord + Hashtags)"]
    Reqs --> Compare["Comparator (Conflicts -> Degraded Gate -> Rules)"]
    Norm --> Compare

    Compare --> Findings["Findings + Summary Counts"]
    Findings --> JSON["out/report.json (RunReport)"]
    Findings --> HTML["out/dashboard.html (Static Self-Contained)"]
```

### Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `src/briefcheck/models.py` | Pydantic v2 schemas (`Requirement`, `PostRecord`, `Finding`, `RunReport`), fixed `Verdict` and `ReasonCode` enums, and type-specific value validators. |
| `src/briefcheck/extract/base.py` | `Extractor` protocol and `ExtractionResult` container (`extractor_mode`, `degraded`, `errors`). |
| `src/briefcheck/extract/rules.py` | Deterministic regex/section parser with exact `[start:end]` character offsets. |
| `src/briefcheck/llm_client.py` | `LLMClient` protocol, scripted `MockLLMClient`, and `HttpLLMClient` with bounded exponential backoff on timeouts and `429`/`5xx`. |
| `src/briefcheck/extract/llm.py` | Fence stripping, Pydantic validation, single repair-prompt retry, quote-grounding verification, and automatic fallback to `RulesExtractor` (`degraded=True`). |
| `src/briefcheck/normalize.py` | Normalizes raw post records (lowercased hashtags, timezone-aware timestamps defaulting naive strings to `Asia/Kolkata`, word-boundary disclosure cues). |
| `src/briefcheck/compare.py` | Detects intra-brief `CONFLICT`s first, evaluates posts/deliverables, enforces `BLOCKED_BY_CONFLICT` vs. universal-reading `VIOLATION`, and enforces the degraded/confidence gate. |
| `src/briefcheck/report.py` | Serializes `RunReport` JSON and renders the self-contained Jinja2 HTML dashboard (`out/dashboard.html`). |
| `src/briefcheck/cli.py` | `argparse` CLI entrypoint (`python -m briefcheck run ...`). |
| `explorer/app.py` | Optional Streamlit explorer for `out/report.json` with mock LLM failure / graceful degradation toggles. |

---

## Verdict Semantics

| Verdict | Meaning | Examples & Reason Codes |
| :--- | :--- | :--- |
| **`PASS`** | Requirement positively satisfied by observed post/brief evidence. | Full caption has `#ad` at start and required hashtags (`PASS_SATISFIED`); 2 of 2 reels delivered. |
| **`VIOLATION`** | Positive proof of non-compliance on complete, non-conflicting data (or violation under *every* reading of a conflict). | Full caption missing `#ad` with `has_media_disclosure_label=false` (`MISSING_DISCLOSURE`); `posted_at` strictly after deadline (`LATE_POST`); deliverable shortfall after campaign end (`COUNT_SHORTFALL`). |
| **`UNKNOWN`** | Compliance cannot be proven either way; **missing data is never converted into `VIOLATION`**. | `caption_truncated=true` (`TRUNCATED_CAPTION`); `posted_at=null` (`NO_TIMESTAMP`); vague rule (`AMBIGUOUS_REQUIREMENT`); `has_media_disclosure_label=null` (`POSSIBLE_MEDIA_DISCLOSURE`); dropped hallucinated quote (`LOW_CONFIDENCE_EXTRACTION`); LLM fallback (`EXTRACTION_DEGRADED`); blocked by conflict (`BLOCKED_BY_CONFLICT`). |
| **`CONFLICT`** | Two clauses in the same brief (e.g., main body vs. `Amendment`) contradict; emits brief-level finding citing **both** spans. | Main deadline `2026-11-15` vs. Amendment `2026-11-22` (`CONFLICTING_DEADLINES`); tag both required & forbidden (`CONFLICTING_HASHTAGS`). |

### Key Design Decisions & Assumptions

1. **Deterministic code owns compliance arithmetic & verdicts**: Even in `llm` mode, the LLM only proposes structured requirements; Pydantic validates schemas, `_ground_evidence` verifies every quote exists in the brief text, and `compare.py` computes every verdict deterministically.
2. **Conservative `B3` ambiguous-disclosure rule**: `B3` states *"Creator must disclose the partnership clearly to followers"* (`ambiguous=True`). Post `P5` contains `#ad` and `has_media_disclosure_label=true`, so it is marked `PASS` with an explanatory note while keeping `ambiguous=True` on the requirement; `P6` has no caption disclosure and `has_media_disclosure_label=null`, so it is `UNKNOWN` (`POSSIBLE_MEDIA_DISCLOSURE`).
3. **Explicit campaign-end encoding (`B5`)**: Deliverable count shortfalls only emit `VIOLATION` (`COUNT_SHORTFALL`) when `period_ended=True` (explicitly marked `Campaign Status: ENDED` in `B5.txt`). Open campaigns with fewer posts emit `UNKNOWN` (`DELIVERABLE_WINDOW_OPEN`).
4. **Timezone & placement conventions**:
   - Bare/naive post timestamps and deadlines with `IST` default to `Asia/Kolkata` (`+05:30`). Brief deadlines lacking any timezone token are marked `ambiguous=True`.
   - `caption_start` disclosure placement checks whether an accepted tag appears within the first 125 characters of the caption.
5. **Degraded-mode safety gate**: Any requirement with confidence `< 0.6` (e.g., ungrounded/hallucinated LLM quote dropped) or evaluated while `degraded=True` downgrades potential `VIOLATION`s to `UNKNOWN`.

---

## 2–3 Minute Demo

A timed walkthrough script is available in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). Quick 2–3 minute run-through:

1. **Run tests & coverage (30s)**
   ```bash
   pytest --cov=briefcheck --cov-report=term-missing
   ```
   Verify all 36 offline tests pass across `src/briefcheck/` (95% statement coverage).

2. **Generate the compliance report & dashboard (20s)**
   ```bash
   python -m briefcheck run --briefs data/briefs --posts data/posts/posts.json --out out/
   ```
   Expected console output:
   ```text
   briefcheck complete [rules, degraded=False] -> PASS=35 VIOLATION=4 UNKNOWN=6 CONFLICT=1 (wrote out\report.json and out\dashboard.html)
   ```

3. **Inspect `out/dashboard.html` (90s)**
   Open `out/dashboard.html` in a browser and highlight:
   - **Summary tiles & badges**: Separate `PASS`, `VIOLATION`, `UNKNOWN`, and `CONFLICT` counts with icon+text badges (`✓ PASS`, `✕ VIOLATION`, `? UNKNOWN`, `⚡ CONFLICT`).
   - **B1 (`P1` vs. `P2`)**: Expand `<details>` on `P2` to inspect the exact brief quote `B1 [...]` and full caption confirming `MISSING_DISCLOSURE` (`VIOLATION`).
   - **B2 (`CONFLICT` + `P3` vs. `P4`)**: Brief-level `CONFLICT` citing both `2026-11-15` (main body) and `2026-11-22` (`Amendment`); `P3` (Nov 18) is `UNKNOWN (BLOCKED_BY_CONFLICT)`, while `P4` (Nov 25) is `VIOLATION (LATE_POST)` under *every* reading.
   - **B3 (`P5` vs. `P6`)**: Vague disclosure clause (`ambiguous=True`) — `P5` passes conservatively with `#ad`, while `P6` (`has_media_disclosure_label=null`) stays `UNKNOWN (POSSIBLE_MEDIA_DISCLOSURE)`.
   - **B4 (`P7` vs. `P8`) & B5 (`P9` vs. `P10`)**: `P8` (`posted_at=null` → `UNKNOWN / NO_TIMESTAMP`), `P10` (`caption_truncated=true` → `UNKNOWN / TRUNCATED_CAPTION`), and `B5` brief-level `VIOLATION (COUNT_SHORTFALL)` (1 of 2 reels delivered after `Campaign Status: ENDED`).

4. **Demonstrate graceful degradation (30s)**
   Run `streamlit run explorer/app.py` and trigger **Malformed LLM JSON** or **API Failure (HTTP 500)** in the sidebar (or review `tests/test_malformed_llm_output.py` and `tests/test_api_failure.py`) to confirm fallback to rules with `degraded=True` and zero false `VIOLATION`s.

---

## Automated Tests

All **36 tests** run completely offline with zero network calls (`MockLLMClient` and `httpx.MockTransport`) and validate against the oracle table in [data/EXPECTED.md](data/EXPECTED.md):

```bash
# Run full test suite with line-by-line coverage
pytest --cov=briefcheck --cov-report=term-missing

# Lint source and tests
ruff check src tests
```

| Test File | Tests | Scope Covered |
| :--- | :---: | :--- |
| `tests/test_extract_rules.py` | 7 | Regex extraction, character offsets, amendments, ambiguous clauses, timezone tokens |
| `tests/test_extract_llm.py` | 3 | Valid structured LLM extraction, quote grounding, `MockLLMClient.rules_mirror()` |
| `tests/test_malformed_llm_output.py` | 4 | Fence stripping, repair-prompt retry, ungrounded quote confidence drop (`< 0.6`), rules fallback |
| `tests/test_api_failure.py` | 6 | Exponential backoff on HTTP `429`/`500`/timeouts, non-retryable `4xx`, `degraded=True` safety gate |
| `tests/test_conflicts.py` | 3 | Conflicting deadlines & hashtags, `BLOCKED_BY_CONFLICT` vs. universal-reading `VIOLATION` |
| `tests/test_compare_compliant.py` | 2 | Compliant post evaluation and deliverable counts (`PASS`) |
| `tests/test_compare_noncompliant.py` | 3 | Missing disclosures, late posts, and ended-campaign shortfalls (`VIOLATION`) |
| `tests/test_compare_ambiguous.py` | 4 | Truncated captions, `null` timestamps, `null` media labels, open deliverable windows (`UNKNOWN`) |
| `tests/test_report.py` | 2 | `RunReport` JSON round-trip and self-contained HTML dashboard rendering |
| `tests/test_end_to_end.py` | 2 | Full CLI/pipeline execution verified against `data/EXPECTED.md` oracle (`rules` & `llm-mock`) |

---

## Limitations

* **Regex extraction is brittle on free-form contracts**: `RulesExtractor` relies on explicit section/line labels (`Required hashtags:`, `Disclosure:`, `Deliverables:`, `Deadline:`, `Amendment`). Unstructured prose contracts require the LLM path or richer NLP parsing.
* **No video or audio analysis**: Spoken disclosures (e.g., *"thanks to Brand X for sponsoring this video"*), on-screen text overlays, or product visibility durations are out of scope; when `has_media_disclosure_label` is `null`, `briefcheck` reports `UNKNOWN` rather than guessing.
* **Timezone assumptions**: Naive post timestamps default to `Asia/Kolkata` (`+05:30`), which assumes India-centric campaigns unless explicit ISO offsets are provided.
* **Synthetic data only**: `B1`–`B5` and `posts.json` use fictional brands and creators authored for evaluation.
* **LLM path validated only with mocks**: `LLMExtractor` and `HttpLLMClient` were tested offline via `MockLLMClient` and `httpx.MockTransport`; live provider endpoints were not called in automated tests.

## What I'd Do Next

1. Add a real PDF/DOCX ingestion layer (preserving page/paragraph offsets into `Evidence`) and fuzzy quote anchoring for OCR'd contracts.
2. Add multi-modal video/audio disclosure verification (transcript + frame OCR) before resolving `POSSIBLE_MEDIA_DISCLOSURE` `UNKNOWN`s.
3. Support campaign-level creator rosters and multi-post amendment timelines with explicit effective-date precedence rules.

---

## AI-Assistance Disclosure

**Google Antigravity** was used to accelerate scaffolding, synthetic data authoring, extractor/comparator implementation, static HTML template generation, and test authoring. See [docs/AI_DISCLOSURE.md](docs/AI_DISCLOSURE.md) for a detailed breakdown of what was generated versus reviewed, fixed, and verified.
