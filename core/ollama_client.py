"""
Ollama Cloud Client — Dual API key load balancer for A.M.Y.

Connects to Ollama Cloud (https://ollama.com/api) using two API keys
in round-robin with automatic failover. If one key is rate-limited or
fails, the other takes over seamlessly.

Implements the /api/chat endpoint (OpenAI-compatible messages format).
"""
import asyncio
import json
import os
import time
from itertools import cycle

import httpx
import structlog

from core.model_broker import get_global_request_gate
from core.execution_evidence import evidence_span, record_bytes

log = structlog.get_logger()

# Load API keys from environment / .env
_env_loaded = False


def _load_env():
    """Load .env file if it exists. Idempotent — safe to call multiple times."""
    global _env_loaded
    if _env_loaded:
        return
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    os.environ.setdefault(key.strip(), value.strip())
    _env_loaded = True


def get_ollama_cloud_api_keys() -> list[str]:
    """Return Ollama Cloud keys in documented priority order.

    ``OLLAMA_CLOUD_API_KEY`` is the primary key documented in README/.env.
    ``OLLAMA_CLOUD_API_KEY_1`` is retained only as a legacy alias when the
    primary key is absent, and ``OLLAMA_CLOUD_API_KEY_2`` is the documented
    failover key. Duplicates are removed while preserving order.
    """
    _load_env()
    primary = os.environ.get("OLLAMA_CLOUD_API_KEY", "")
    legacy_primary = os.environ.get("OLLAMA_CLOUD_API_KEY_1", "")
    ordered = [
        primary or legacy_primary,
        os.environ.get("OLLAMA_CLOUD_API_KEY_2", ""),
    ]
    keys: list[str] = []
    seen: set[str] = set()
    for key in ordered:
        key = key.strip()
        if key and key not in seen:
            keys.append(key)
            seen.add(key)
    return keys


def get_primary_ollama_cloud_api_key() -> str:
    """Return the first configured Ollama Cloud key, or an empty string."""
    keys = get_ollama_cloud_api_keys()
    return keys[0] if keys else ""


class OllamaCloudClient:
    """
    Async client for Ollama Cloud API with dual-key round-robin.

    Usage:
        client = OllamaCloudClient(config)
        response = await client.chat(model="glm5.1", messages=[...])
    """

    def __init__(self, config: dict):
        _load_env()  # Lazy: only loads .env the first time
        self.base_url = config.get("base_url", "https://ollama.com/api")
        self.config = config

        # Load API keys (primary + legacy alias + optional failover).
        self._keys = get_ollama_cloud_api_keys()
        if not self._keys:
            raise ValueError(
                "No Ollama Cloud API keys found. "
                "Set OLLAMA_CLOUD_API_KEY and/or OLLAMA_CLOUD_API_KEY_2 in .env"
            )

        self._key_cycle = cycle(range(len(self._keys)))
        self._key_failures: dict[int, float] = {}  # key_index → last_failure_time
        self._cooldown_seconds = 120  # Wait 2 min before retrying a rate-limited key
        # Every OllamaCloudClient in this process shares the same transport gate.
        # This is the enforcement layer beneath the priority-aware ModelBroker, and
        # prevents legacy direct clients from exceeding the three-call plan limit.
        configured_limit = config.get("max_concurrency")
        self._request_gate = get_global_request_gate(
            int(configured_limit) if configured_limit is not None else None
        )

        # Shared httpx async client (connection pooling)
        self._http: httpx.AsyncClient | None = None

        log.info(
            "ollama_cloud.initialized",
            base_url=self.base_url,
            keys_loaded=len(self._keys),
        )

    def _read_timeout(self) -> float:
        # Per-byte read timeout. Ollama Cloud latency for newer models is very
        # spiky (2s one call, >120s the next when queued). Override with
        # config["read_timeout"] or env OLLAMA_READ_TIMEOUT.
        return float(
            self.config.get("read_timeout")
            or os.environ.get("OLLAMA_READ_TIMEOUT", "120")
        )

    def _total_timeout(self) -> float:
        # Hard WALL-CLOCK cap on a single request. httpx's read timeout only
        # fires between bytes, so a model that *streams* its 'thinking' slowly
        # (e.g. minimax-m3) never trips it and can run for many minutes. This
        # total cap guarantees a single chat() call cannot hang a cognitive
        # cycle. Override with config["total_timeout"] / OLLAMA_TOTAL_TIMEOUT.
        return float(
            self.config.get("total_timeout")
            or os.environ.get("OLLAMA_TOTAL_TIMEOUT", "90")
        )

    async def _get_http(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(self._read_timeout(), connect=10.0)
            )
        return self._http

    def _pick_key(self) -> tuple[int, str]:
        """Pick the next available API key (round-robin with cooldown)."""
        now = time.time()
        for _ in range(len(self._keys)):
            idx = next(self._key_cycle)
            last_fail = self._key_failures.get(idx, 0)
            if now - last_fail > self._cooldown_seconds:
                return idx, self._keys[idx]

        # All keys in cooldown — use the least recently failed one
        idx = min(self._key_failures, key=self._key_failures.get, default=0)
        return idx, self._keys[idx]

    async def chat(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
        format_json: bool = False,
        format_schema: dict | None = None,
        num_ctx: int | None = None,
        think: bool | str | None = None,
    ) -> dict:
        """
        Send a chat completion request to Ollama Cloud.

        ``think=False`` disables the reasoning trace on thinking models
        (glm-5.1 etc.). This matters for structured-output calls: a thinking
        model can burn the entire ``num_predict`` budget on its hidden trace
        and return an EMPTY ``content`` (we observed eval_count == max_tokens
        with 9k chars of thinking and 7 chars of content), which downstream
        JSON parsing reads as a failure.

        Returns the full response dict with 'message' containing the assistant reply.
        """
        payload: dict = {
            "model": model,
            "messages": messages,
            "stream": stream,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if num_ctx:
            payload["options"]["num_ctx"] = num_ctx
        if format_json and format_schema is not None:
            raise ValueError("format_json and format_schema are mutually exclusive")
        if format_schema is not None:
            payload["format"] = format_schema
        elif format_json:
            payload["format"] = "json"
        if think is not None:
            payload["think"] = think

        # Try with failover. ``max_attempts`` (config) lets a single key retry
        # transient failures (stalled streams, timeouts, 429/5xx) with backoff
        # instead of losing the whole cognitive cycle on one hung request.
        last_error = None
        attempts = max(len(self._keys), int(self.config.get("max_attempts") or len(self._keys)))
        backoff = float(self.config.get("retry_backoff_seconds") or 3)
        for attempt in range(attempts):
            key_idx, api_key = self._pick_key()
            try:
                result = await self._do_request(
                    endpoint="/chat",
                    payload=payload,
                    api_key=api_key,
                )
                # Clear failure record on success
                self._key_failures.pop(key_idx, None)
                return result
            except Exception as e:
                last_error = e
                self._record_failure(key_idx, e)
                err_msg = type(e).__name__ + (f': {e}' if str(e) else '')
                log.warning(
                    "ollama_cloud.key_failed",
                    key_index=key_idx,
                    error=err_msg,
                    attempt=attempt + 1,
                    of=attempts,
                    retry_after=getattr(e, "retry_after", None),
                )
                status = getattr(getattr(e, "response", None), "status_code", None)
                if status is not None and 400 <= status < 500 and status not in (408, 429):
                    break  # a malformed request will not succeed on retry
                if getattr(self, "_closing", False):
                    break  # shutting down: do not keep the process alive with retries
                if attempt < attempts - 1:
                    retry_after = getattr(e, "retry_after", None)
                    delay = retry_after if retry_after else min(60.0, backoff * (2 ** attempt))
                    await asyncio.sleep(delay)

        raise RuntimeError(f"All Ollama Cloud keys failed. Last error: {type(last_error).__name__}: {last_error}")

    async def generate(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
        format_json: bool = False,
    ) -> dict:
        """Simple generate (non-chat) endpoint."""
        payload: dict = {
            "model": model,
            "prompt": prompt,
            "stream": stream,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if format_json:
            payload["format"] = "json"

        last_error = None
        for attempt in range(len(self._keys)):
            key_idx, api_key = self._pick_key()
            try:
                result = await self._do_request("/generate", payload, api_key)
                self._key_failures.pop(key_idx, None)
                return result
            except Exception as e:
                last_error = e
                self._record_failure(key_idx, e)

        raise RuntimeError(f"All keys failed. Last error: {last_error}")

    async def embed(self, model: str, input_text: str | list[str]) -> list[list[float]]:
        """Generate embeddings (with the same key failover as chat/generate)."""
        payload = {
            "model": model,
            "input": input_text,
        }
        last_error = None
        for attempt in range(len(self._keys)):
            key_idx, api_key = self._pick_key()
            try:
                result = await self._do_request("/embed", payload, api_key)
                self._key_failures.pop(key_idx, None)
                return result.get("embeddings", [])
            except Exception as e:
                last_error = e
                self._record_failure(key_idx, e)
                if attempt < len(self._keys) - 1:
                    await asyncio.sleep(1)
        raise RuntimeError(f"All keys failed for embed. Last error: {last_error}")

    async def _do_streamed_chat(self, payload: dict, api_key: str) -> dict:
        """POST /chat with stream=true and return the assembled non-streamed shape.

        Streaming lets the client tell a slow-but-alive generation (chunks keep
        arriving) from a request the server has silently parked: no first chunk
        within ``first_byte_timeout`` or a gap longer than ``idle_timeout`` raises
        TimeoutError at once, and chat() retries it, instead of waiting for the
        whole ``total_timeout``.
        """
        first_byte_timeout = float(self.config.get("first_byte_timeout") or 300)
        idle_timeout = float(self.config.get("idle_timeout") or 180)
        total_timeout = self._total_timeout()
        sent = dict(payload)
        sent["stream"] = True
        body = json.dumps(sent).encode("utf-8")
        with evidence_span("llm.transport", {
            "endpoint": "/chat", "base_url": self.base_url, "payload": payload, "transport": "stream",
        }) as span:
            http = await self._get_http()
            url = f"{self.base_url}/chat"
            request_gate = getattr(self, "_request_gate", None) or get_global_request_gate()
            raw = bytearray()
            content_parts: list[str] = []
            thinking_parts: list[str] = []
            tool_calls: list = []
            final: dict | None = None
            receipt: dict = {"request_body": record_bytes("llm-request-body", body, "application/json")}
            async with request_gate.slot():
                started = time.monotonic()
                request = http.build_request(
                    "POST", url, content=body,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    timeout=httpx.Timeout(connect=15.0, read=None, write=60.0, pool=60.0),
                )
                # The response headers can also be withheld by a parked request:
                # bound the wait for them with the same first-byte budget.
                header_timeout = min(first_byte_timeout, total_timeout)
                try:
                    response = await asyncio.wait_for(http.send(request, stream=True),
                                                      timeout=header_timeout)
                except (asyncio.TimeoutError, TimeoutError):
                    raise TimeoutError(f"stream stalled: no response headers for {header_timeout:.0f}s") from None
                try:
                    receipt["status_code"] = response.status_code
                    if response.status_code != 200:
                        err_body = await response.aread()
                        receipt["response_body"] = record_bytes("llm-response-body", err_body, "application/json")
                        span.result({"receipt": receipt})
                        err = httpx.HTTPStatusError(
                            f"Ollama Cloud returned {response.status_code}: {err_body[:500].decode('utf-8', 'ignore')}",
                            request=response.request, response=response,
                        )
                        if response.status_code in (429, 503):
                            err.retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
                        raise err
                    lines = response.aiter_lines().__aiter__()
                    got_first = False
                    while True:
                        remaining = total_timeout - (time.monotonic() - started)
                        if remaining <= 0:
                            raise TimeoutError(f"stream exceeded total_timeout {total_timeout:.0f}s")
                        wait = min(remaining, idle_timeout if got_first else first_byte_timeout)
                        try:
                            line = await asyncio.wait_for(lines.__anext__(), timeout=wait)
                        except StopAsyncIteration:
                            break
                        except (asyncio.TimeoutError, TimeoutError):
                            raise TimeoutError(
                                f"stream stalled: no data for {wait:.0f}s "
                                f"({'after' if got_first else 'before'} the first chunk)") from None
                        got_first = True
                        raw.extend(line.encode("utf-8") + b"\n")
                        if not line.strip():
                            continue
                        chunk = json.loads(line)
                        if chunk.get("error"):
                            raise RuntimeError(f"Ollama stream error: {chunk['error']}")
                        msg = chunk.get("message") or {}
                        if msg.get("content"):
                            content_parts.append(msg["content"])
                        if msg.get("thinking"):
                            thinking_parts.append(msg["thinking"])
                        if msg.get("tool_calls"):
                            tool_calls.extend(msg["tool_calls"])
                        if chunk.get("done"):
                            final = chunk
                            break
                finally:
                    await response.aclose()
            receipt["response_body"] = record_bytes("llm-response-body", bytes(raw), "application/x-ndjson")
            if final is None:
                span.result({"receipt": receipt})
                raise TimeoutError("stream ended before the final 'done' chunk")
            message = {"role": "assistant", "content": "".join(content_parts)}
            if thinking_parts:
                message["thinking"] = "".join(thinking_parts)
            if tool_calls:
                message["tool_calls"] = tool_calls
            result = {k: v for k, v in final.items() if k != "message"}
            result["message"] = message
            span.result({"receipt": receipt, "response": result})
            return result

    async def _do_request(self, endpoint: str, payload: dict, api_key: str) -> dict:
        """Execute a single HTTP request to Ollama Cloud.

        Wrapped in a hard wall-clock timeout so a slowly-streaming model can
        never hang a cognitive cycle (httpx's read timeout only fires between
        bytes and is defeated by continuous 'thinking' token streams).
        """
        if endpoint == "/chat" and self.config.get("stream_transport") and not payload.get("stream"):
            return await self._do_streamed_chat(payload, api_key)
        with evidence_span("llm.transport", {
            "endpoint": endpoint, "base_url": self.base_url, "payload": payload,
        }) as span:
            http = await self._get_http()
            url = f"{self.base_url}{endpoint}"
            request_gate = getattr(self, "_request_gate", None)
            if request_gate is None:
                # Some hermetic tests construct clients without loading keys.
                request_gate = get_global_request_gate()
            async with request_gate.slot():
                response = await asyncio.wait_for(
                    http.post(
                        url, json=payload,
                        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    ),
                    timeout=self._total_timeout(),
                )

            # Retain exact body bytes before decoding or raising on HTTP status.
            # Authorization headers and API keys never enter this receipt.
            receipt = {"status_code": response.status_code}
            response_body = getattr(response, "content", None)
            if isinstance(response_body, bytes):
                receipt["response_body"] = record_bytes("llm-response-body", response_body, "application/json")
            try:
                sent_body = response.request.content
            except (AttributeError, RuntimeError, httpx.RequestNotRead):
                sent_body = None
            if isinstance(sent_body, bytes):
                receipt["request_body"] = record_bytes("llm-request-body", sent_body, "application/json")
            span.result({"receipt": receipt})

            if response.status_code != 200:
                body = response.text[:500]
                err = httpx.HTTPStatusError(
                    f"Ollama Cloud returned {response.status_code}: {body}",
                    request=response.request, response=response,
                )
                if response.status_code in (429, 503):
                    err.retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
                raise err

            result = response.json()
            span.result({"receipt": receipt, "response": result})
            return result

    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        """Parse a Retry-After header (delta-seconds form). Returns None if
        absent/unparseable (HTTP-date form is uncommon here and ignored)."""
        if not value:
            return None
        try:
            return max(0.0, float(value.strip()))
        except (ValueError, AttributeError):
            return None

    def _record_failure(self, key_idx: int, exc: Exception) -> None:
        """Mark a key failed, extending the cooldown to honor a 429 Retry-After."""
        retry_after = getattr(exc, "retry_after", None)
        if retry_after:
            # Encode the desired ready-time within the fixed-cooldown scheme:
            # _pick_key compares (now - last_fail) > cooldown, so set last_fail
            # so the key becomes available exactly retry_after seconds from now.
            self._key_failures[key_idx] = time.time() + retry_after - self._cooldown_seconds
        else:
            self._key_failures[key_idx] = time.time()

    async def close(self):
        """Close the HTTP client."""
        self._closing = True
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    async def health_check(self) -> dict:
        """Check if both API keys work."""
        results = {}
        for i, key in enumerate(self._keys):
            try:
                http = await self._get_http()
                resp = await http.get(
                    f"{self.base_url}/../api/version",
                    headers={"Authorization": f"Bearer {key}"},
                    timeout=10.0,
                )
                results[f"key_{i+1}"] = {
                    "status": "ok" if resp.status_code == 200 else f"error_{resp.status_code}",
                }
            except Exception as e:
                results[f"key_{i+1}"] = {"status": "error", "message": str(e)}
        return results
