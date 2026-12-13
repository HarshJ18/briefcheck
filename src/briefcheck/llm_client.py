"""LLM client protocol, offline mock client, and OpenAI-compatible HTTP client."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

import httpx


class LLMError(Exception):
    """Base error raised when an LLM completion call fails."""


class LLMTimeoutError(TimeoutError, LLMError):
    """Raised when an LLM request times out after bounded retries."""


class LLMHTTPError(LLMError):
    """Raised when an LLM HTTP endpoint returns a non-2xx status."""

    def __init__(self, status_code: int, message: str = "") -> None:
        self.status_code = status_code
        super().__init__(message or f"HTTP {status_code} from LLM endpoint")


class LLMClient(Protocol):
    """Minimal protocol for text-completion backends."""

    def complete(self, prompt: str, timeout: float = 15.0) -> str:
        """Send a prompt to the model and return raw text output."""
        ...


ScriptedItem = str | Exception | Callable[[str], str]


class MockLLMClient:
    """Deterministic scripted LLM client for offline tests and CLI `--extractor llm-mock`."""

    def __init__(self, responses: Sequence[ScriptedItem] | ScriptedItem) -> None:
        if isinstance(responses, (str, Exception)) or callable(responses):
            self._queue: list[ScriptedItem] = [responses]
        else:
            self._queue = list(responses)
        self.calls: list[tuple[str, float]] = []

    def complete(self, prompt: str, timeout: float = 15.0) -> str:
        self.calls.append((prompt, timeout))
        if not self._queue:
            raise RuntimeError("MockLLMClient exhausted scripted responses")
        item = self._queue.pop(0) if len(self._queue) > 1 else self._queue[0]
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(prompt)
        return item

    @classmethod
    def rules_mirror(cls) -> MockLLMClient:
        """Return a deterministic mock that mirrors RulesExtractor output as valid LLM JSON.

        Useful for exercising the full `llm-mock` pipeline offline on arbitrary briefs.
        """
        from briefcheck.extract.rules import RulesExtractor

        def _respond(prompt: str) -> str:
            marker = "--- BRIEF START ---\n"
            end_marker = "\n--- BRIEF END ---"
            if marker in prompt and end_marker in prompt:
                header_part, rest = prompt.split(marker, 1)
                brief_text, _ = rest.split(end_marker, 1)
                brief_id = "BRIEF"
                for line in header_part.splitlines():
                    if line.startswith("BRIEF_ID:"):
                        brief_id = line.split(":", 1)[1].strip()
                        break
                reqs = RulesExtractor().extract(brief_id, brief_text).requirements
                payload = {"requirements": [r.model_dump(mode="json") for r in reqs]}
                return json.dumps(payload)
            return json.dumps({"requirements": []})

        return cls(_respond)


class HttpLLMClient:
    """Generic OpenAI-compatible / Ollama HTTP chat-completions client with bounded retries."""

    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        *,
        max_retries: int = 2,
        base_delay: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (
            base_url or os.environ.get("BRIEFCHECK_LLM_BASE_URL", "http://localhost:11434/v1")
        ).rstrip("/")
        self.model = model or os.environ.get("BRIEFCHECK_LLM_MODEL", "llama3.1")
        self.api_key = api_key if api_key is not None else os.environ.get("BRIEFCHECK_LLM_API_KEY")
        self.max_retries = max_retries
        self.base_delay = base_delay
        self._sleep = sleep
        self._transport = transport

    def complete(self, prompt: str, timeout: float = 15.0) -> str:
        """Call `/chat/completions` with exponential backoff on timeouts and 429/5xx."""
        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": prompt}],
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=timeout, transport=self._transport) as client:
                    resp = client.post(url, headers=headers, json=body)

                if resp.status_code in self.RETRYABLE_STATUS_CODES:
                    raise LLMHTTPError(
                        resp.status_code,
                        f"Retryable HTTP {resp.status_code}: {resp.text[:200]}",
                    )
                if resp.status_code >= 400:
                    raise LLMHTTPError(
                        resp.status_code,
                        f"HTTP {resp.status_code}: {resp.text[:200]}",
                    )

                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError("LLM response contained no choices")
                content = choices[0].get("message", {}).get("content", "")
                if not isinstance(content, str) or not content.strip():
                    raise LLMError("LLM response choice had empty content")
                return content

            except (httpx.TimeoutException, TimeoutError) as exc:
                last_exc = LLMTimeoutError(f"LLM request timed out: {exc}")
            except httpx.TransportError as exc:
                last_exc = LLMError(f"LLM transport failure: {exc}")
            except LLMHTTPError as exc:
                if exc.status_code not in self.RETRYABLE_STATUS_CODES:
                    raise
                last_exc = exc

            if attempt < self.max_retries:
                self._sleep(self.base_delay * (2**attempt))

        assert last_exc is not None
        raise last_exc

