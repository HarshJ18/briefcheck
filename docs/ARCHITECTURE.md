# Architecture Overview

`briefcheck` is structured as a pure-Python, zero-database, zero-webserver compliance pipeline:

```mermaid
flowchart TD
    A["Briefs (.txt) + posts.json"] --> B["Extraction (RulesExtractor or LLMExtractor)"]
    B --> C["Evidence Grounding & Schema Validation"]
    C --> D["Post Normalization (normalize.py)"]
    D --> E["Intra-Brief Conflict Detection"]
    E --> F["Per-Post & Deliverable Evaluation"]
    F --> G["Degraded / Confidence Gate"]
    G --> H["RunReport (JSON + Self-Contained HTML)"]
```

## Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `models.py` | Pydantic v2 schemas (`Requirement`, `PostRecord`, `Finding`, `RunReport`), fixed `Verdict` and `ReasonCode` enums, and type-specific value validators. |
| `extract/base.py` | `Extractor` protocol and `ExtractionResult` container (`extractor_mode`, `degraded`, `errors`). |
| `extract/rules.py` | Deterministic regex/section parser for `Required/Forbidden hashtags`, `Disclosure`, `Deliverables`, `Deadline`, and `Amendment` blocks with exact `[start:end]` character offsets. |
| `llm_client.py` | `LLMClient` protocol, scripted `MockLLMClient`, and `HttpLLMClient` (OpenAI-compatible `/chat/completions`, env-configured, bounded exponential backoff on timeouts and 429/5xx). |
| `extract/llm.py` | Fence stripping, Pydantic validation, single repair-prompt retry, anti-hallucination quote verification, and automatic fallback to `RulesExtractor` (`degraded=True`). |
| `normalize.py` | Normalizes raw post dicts into `PostRecord` (lowercase deduplicated hashtags, aware timestamps defaulting naive strings to `Asia/Kolkata`, word-boundary disclosure cue matching). |
| `compare.py` | Detects `CONFLICT`s first, evaluates posts/deliverables against requirements, enforces `BLOCKED_BY_CONFLICT` vs. universal-reading `VIOLATION`, and enforces the degraded/confidence gate. |
| `report.py` | Serializes `RunReport` JSON and renders a self-contained Jinja2 HTML dashboard (`autoescape=True`, inline CSS, icon+text+color badges, `<details>` evidence spans). |
| `cli.py` | `argparse` entrypoint (`python -m briefcheck run ...`) orchestrating the pipeline. |

## Core Invariants

1. **Missing Data Never Becomes `VIOLATION`**: Truncated captions, `null` timestamps, `null` media disclosure labels, vague contract clauses, and open deliverable windows all map to `UNKNOWN`.
2. **Conflicts Never Silently Resolve**: Contradicting clauses within a brief emit a `CONFLICT` citing both spans. Posts are `UNKNOWN (BLOCKED_BY_CONFLICT)` unless a violation holds under every reading of the conflict.
3. **LLM Failures Never Manufacture Violations**: After one repair retry or bounded HTTP retries, failures fall back to deterministic rules with `degraded=True`, and potential violations under degraded or low-confidence (`< 0.6`) data downgrade to `UNKNOWN`.

