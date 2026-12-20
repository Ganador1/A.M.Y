"""
Atlas Tools — Direct access to Atlas scientific tools from AMY.

Provides literature search and computational tools without requiring the full
manuscript peer-review cycle. AMY uses this interface to test hypotheses,
run calculations and simulations, and seek corroborating or falsifying evidence.
"""
import asyncio
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import structlog
from core.execution_evidence import evidence_span

log = structlog.get_logger()

def _resolve_atlas_root() -> Path:
    override = os.getenv("AMY_ATLAS_ROOT")
    if override:
        return Path(override).expanduser()
    return Path(__file__).parent.parent / "atlas"


def _resolve_atlas_python(atlas_root: Path) -> Path:
    override = os.getenv("AMY_ATLAS_PYTHON")
    if override:
        return Path(override).expanduser()
    return atlas_root / ".venv_new" / "bin" / "python3"


ATLAS_ROOT = _resolve_atlas_root()
ATLAS_VENV_PYTHON = _resolve_atlas_python(ATLAS_ROOT)
ATLAS_RESULT_MARKER = "__ATLAS_RESULT__"

_SAFE_ATLAS_SUBPROCESS_ENV_KEYS = frozenset(
    {
        "PATH",
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "HOME",
        "TMPDIR",
        "USER",
        "LOGNAME",
        "SHELL",
        "TERM",
        "PYTHONNOUSERSITE",
        "LEAN_PATH",
        "LEAN_SRC_PATH",
        "ELAN_HOME",
        "ELAN_TOOLCHAIN",
    }
)

UNUSABLE_TOOL_OUTPUT_MARKERS = (
    "atlas no disponible",
    "tool not found",
    "not found. available:",
    "unknown operation",
    "error:",
    "error executing",
    "symbolic calculus error",
    "could not parse",
    "failed to parse",
    "format should",
    "traceback",
    "not implemented",
    "placeholder",
    "mock",
    "mock implementation",
    "mock output",
    "dummy",
)

WEAK_EVIDENCE_TOOLS = {
    "gnome_materials": "placeholder materials service; useful only as a demo lookup",
    "validate_hypothesis": "heuristic validator; useful for triage, not evidence",
}

_ATLAS_MISUSE_MODULE = None


def _load_atlas_misuse_guard_module():
    global _ATLAS_MISUSE_MODULE
    if _ATLAS_MISUSE_MODULE is not None:
        return _ATLAS_MISUSE_MODULE
    module_path = ATLAS_ROOT / "app" / "security" / "misuse_guard.py"
    spec = importlib.util.spec_from_file_location("_atlas_app_security_misuse_guard", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load Atlas misuse guard from {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _ATLAS_MISUSE_MODULE = module
    return module


def _evaluate_atlas_misuse_or_fail_closed(
    *, operation: str, content: str, domain: str = "", tool_name: str = ""
) -> dict:
    try:
        module = _load_atlas_misuse_guard_module()
        return module.misuse_guard.evaluate(
            operation=operation,
            content=content,
            domain=domain,
            tool_name=tool_name,
            actor_id=os.getenv("ATLAS_ACTOR_ID", "amy_atlas_tools"),
        ).to_dict()
    except Exception as exc:
        return {
            "allowed": False,
            "action": "block",
            "risk_level": "critical",
            "reasons": [f"Atlas misuse guard unavailable: {exc}"],
            "matched_rules": ["MISUSE_GUARD_UNAVAILABLE"],
            "decision_id": "fail-closed",
        }


def _atlas_misuse_blocked_message(decision: dict) -> str:
    try:
        module = _load_atlas_misuse_guard_module()
        return module.format_blocked_message(decision)
    except Exception:
        reasons = "; ".join(decision.get("reasons") or ["Misuse policy violation"])
        rules = ",".join(decision.get("matched_rules") or [])
        return f"Blocked by Atlas misuse policy: {reasons} (rules={rules}; decision_id={decision.get('decision_id')})"


def _evaluate_safety_or_fail_closed(
    *, operation: str, content: str, domain: str = "", tool_name: str = ""
) -> dict:
    try:
        from core.safety_kernel import evaluate_safety

        return evaluate_safety(
            operation=operation,
            content=content,
            domain=domain,
            tool_name=tool_name,
        ).to_dict()
    except Exception as exc:
        return {
            "allowed": False,
            "action": "block",
            "risk_level": "critical",
            "reasons": [f"safety kernel unavailable: {exc}"],
            "matched_rules": ["SAFETY_KERNEL_UNAVAILABLE"],
            "decision_id": "fail-closed",
        }


def _blocked_message(decision: dict) -> str:
    try:
        from core.safety_kernel import blocked_message

        return blocked_message(decision)
    except Exception:
        reasons = "; ".join(decision.get("reasons") or ["Safety policy violation"])
        return f"Blocked by safety policy: {reasons} (decision_id={decision.get('decision_id')})"


def _primary_ollama_api_key() -> str:
    try:
        from core.ollama_client import get_primary_ollama_cloud_api_key

        return get_primary_ollama_cloud_api_key()
    except Exception:
        return (
            os.getenv("OLLAMA_CLOUD_API_KEY", "")
            or os.getenv("OLLAMA_CLOUD_API_KEY_1", "")
            or os.getenv("OLLAMA_CLOUD_API_KEY_2", "")
        )


def _build_atlas_subprocess_env(*, ollama_api_key: str = "") -> dict[str, str]:
    """Build a minimal Atlas environment, including Ollama only explicitly."""
    extra = {
        "ENABLE_REDIS_CACHE": "false",
        "MPLBACKEND": "Agg",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OLLAMA_BASE_URL": "https://ollama.com",
    }
    # Explicit operator-owned laboratory location; never accepted from tool input.
    for key in ("AMY_ML_LAB_ROOT", "AMY_ML_DATA_ROOT", "AMY_ML_DEADLINE_UNIX", "AMY_ML_PROFILE_PATH",
                "AMY_ML_TRAINING_SLOT_ROOT", "AMY_ML_TRAINING_SLOTS", "AMY_ML_CODE_PROTOCOL",
                "AMY_ML_CODE_ARM", "AMY_ML_LITERATURE_RECEIPTS",
                "ATLAS_RUNTIME_KEY_PATH"):
        if os.getenv(key):
            extra[key] = os.environ[key]
    # Ensure Lean 4 / Mathlib paths are populated for child processes
    try:
        try:
            from core.lean4_env import get_lean_env
        except ImportError:
            from app.services.theorem_proving.lean4_env import get_lean_env
        lean_env = get_lean_env()
        for k in ("LEAN_PATH", "LEAN_SRC_PATH", "ELAN_HOME"):
            if k in lean_env:
                extra[k] = lean_env[k]
    except Exception:
        pass

    try:
        from core.security_hardening_v2 import sanitize_subprocess_env
    except ImportError:
        env = {
            key: os.environ[key]
            for key in _SAFE_ATLAS_SUBPROCESS_ENV_KEYS
            if key in os.environ
        }
        env.update(extra)
        if ollama_api_key:
            env["OLLAMA_API_KEY"] = ollama_api_key
        return env

    return sanitize_subprocess_env(
        extra=extra,
        include_ollama_key=ollama_api_key,
    )


def assess_tool_output(output: object, tool_name: str | None = None, *,
                       tool_input: object = None) -> dict:
    """
    Classify whether an Atlas tool output is safe to treat as a real result.

    This is intentionally conservative for scientific provenance: operational
    failures, mocks, placeholders, and unimplemented tools are not evidence.
    """
    from core.scientific_certificate_checks import check_scientific_certificate
    normalized_tool = (tool_name or "").strip().lower()
    from core.tool_result_contracts import failure_markers
    hard_rejections = failure_markers(output)
    audit = check_scientific_certificate(normalized_tool, output, expected_input=tool_input)
    if audit is not None:
        valid = audit["valid"] is True and not hard_rejections
        markers = ([] if valid else ["scientific certificate validation failed"]) + hard_rejections
        if not valid and normalized_tool == "h2_rhf_certificate":
            unavailable = any(error.startswith(("ImportError:", "ModuleNotFoundError:")) for error in audit["errors"])
            markers.append("h2 verifier unavailable or failed" if unavailable else "h2 independent verification failed")
        return {
            "usable": valid,
            "evidence_level": ("numerical_consistency" if normalized_tool == "h2_rhf_certificate"
                               else "exact_model_computation") if valid else "none",
            "markers": markers, "warnings": audit["errors"], "preview": str(output or "")[:500],
            "certificate_verified": valid, "input_bound": audit["input_bound"],
            "verification_scope": audit["scope"], "certificate_kind": audit["certificate_kind"],
            "independent_verification": audit["verification"], "verified_summary": audit["summary"] if valid else None,
            "scientific_truth_verified": False, "novelty_verified": False, "authenticated": False,
        }
    text = str(output or "")
    # BaseService failures are returned as JSON, not an "Error:" prefix.
    # Only an explicit boolean false is a failure signal; numeric error
    # estimates or prose mentioning errors do not imply a failed operation.
    structured = output if isinstance(output, dict) else None
    if structured is None:
        try:
            structured = json.loads(text)
        except (ValueError, TypeError, RecursionError):
            pass
    reported_failure = isinstance(structured, dict) and structured.get("success") is False
    # Atlas dispatchers return these operational rejections as plain text or
    # as a top-level error field. Match the error envelope, not mentions in
    # scientific prose, quotations, or nested observational data.
    rejection_text = structured.get("error") if isinstance(structured, dict) else text
    unsupported_dispatch = isinstance(rejection_text, str) and bool(re.match(
        r"\A\s*(?:Error:\s*)?Unknown (?:test type|system|circuit(?: type)?)\s*(?=[:'\"]|\Z)",
        rejection_text, re.IGNORECASE,
    ))
    text_lower = text.lower()
    markers = [
        marker
        for marker in UNUSABLE_TOOL_OUTPUT_MARKERS
        if marker != "error:" and marker in text_lower
    ]
    if re.search(r"(?im)^\s*error\s*:", text):
        markers.append("error:")
    if reported_failure:
        markers.append("service reported success:false")
    if unsupported_dispatch:
        markers.append("unsupported tool operation")
    markers = list(dict.fromkeys(markers + hard_rejections))
    warnings = []
    evidence_level = "operational_only"

    if re.search(r"molecular weight of .+?:\s*0+(?:\.0+)?\s*g/mol", text_lower):
        markers.append("zero molecular weight")

    mixed_evidence_report = "toolevidenceorchestrator corroboration" in text_lower
    if mixed_evidence_report:
        real_success_match = re.search(r"real_success_count:\s*([0-9]+(?:\.[0-9]+)?)", text)
        real_success_count = 0.0
        if real_success_match:
            try:
                real_success_count = float(real_success_match.group(1))
            except ValueError:
                real_success_count = 0.0
        if real_success_count > 0:
            markers = [marker for marker in markers if marker != "mock"]
            evidence_level = "mixed"
            warnings.append("mixed evidence report")
        else:
            evidence_level = "none"
            markers.append("no real evidence")
            warnings.append("orchestrator report contains no successful real evidence")

    normalized_tool = (tool_name or "").strip().lower()
    if normalized_tool in WEAK_EVIDENCE_TOOLS:
        evidence_level = "weak"
        markers.append("known weak evidence tool")
    if reported_failure or unsupported_dispatch or hard_rejections:
        evidence_level = "none"
    return {
        "usable": not markers and bool(text.strip()),
        "evidence_level": evidence_level,
        "markers": markers,
        "warnings": warnings,
        "preview": text[:500],
        "certificate_verified": False, "input_bound": False,
        "verification_scope": "unverified_tool_output", "scientific_truth_verified": False,
        "novelty_verified": False, "authenticated": False,
    }


class AtlasTools:
    """Lightweight interface to scientific tools through a persistent Atlas worker."""

    def __init__(self):
        self.available = ATLAS_VENV_PYTHON.exists() and ATLAS_ROOT.exists()
        self._worker = None
        self._worker_ready = False
        self._lock = None
        self._start_lock = None
        self._owner_loop = None
        self._startup_count = 0
        self._last_startup_seconds = None
        # Monotonic per-instance request id. Hardcoded ids (ping/list/describe
        # all used id=0; run_tool used hash(tool_name)) could collide, so a
        # stale response left in the pipe after a timeout could be mis-matched
        # to a later request. A strictly increasing id makes every request
        # uniquely identifiable.
        self._req_id = 0
        if not self.available:
            log.warning("atlas_tools.unavailable")

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _worker_entrypoint(self) -> Path:
        """Code-owned worker entrypoint; experimental subclasses may override it."""
        return Path(__file__).parent / "atlas_worker.py"

    async def _ensure_worker(self):
        """Start the persistent worker if it is not active.

        Leaves self._worker set ONLY if the worker started and passed the ping
        handshake; otherwise it is torn down and left None so callers can detect
        the failure (rather than dereferencing a half-dead worker)."""
        loop = asyncio.get_running_loop()
        owner_loop = getattr(self, "_owner_loop", None)
        if owner_loop is not None and owner_loop is not loop:
            if self._worker is not None:
                raise RuntimeError(
                    "AtlasTools is bound to another event loop; close it in "
                    "its owning loop and create a new AtlasTools instance"
                )
            # No live worker: discard old-loop locks and safely rebind.
            self._lock = None
            self._start_lock = None
        self._owner_loop = loop

        if (
            self._worker is not None
            and getattr(self, "_worker_ready", False)
            and self._worker.returncode is None
            and not self._worker.stdin.is_closing()
        ):
            return

        if getattr(self, "_start_lock", None) is None:
            self._start_lock = asyncio.Lock()
        async with self._start_lock:
            if (
                self._worker is not None
                and getattr(self, "_worker_ready", False)
                and self._worker.returncode is None
                and not self._worker.stdin.is_closing()
            ):
                return
            if self._worker is not None:
                await self._reset_worker()
            if self._lock is None:
                self._lock = asyncio.Lock()
            startup_started = time.monotonic()
            worker_script = self._worker_entrypoint()
            worker_env = _build_atlas_subprocess_env(
                ollama_api_key=_primary_ollama_api_key()
            )
            worker_env["AMY_ATLAS_ROOT"] = str(ATLAS_ROOT.resolve())
            self._worker = await asyncio.create_subprocess_exec(
                str(ATLAS_VENV_PYTHON), str(worker_script),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                cwd=str(ATLAS_ROOT),
                env=worker_env,
            )
            self._worker_ready = False
            # Check that the worker responds before exposing it to callers
            # waiting on the startup lock.
            response = await self._send_request(
                {"id": self._next_id(), "action": "ping"}
            )
            if response.get("result") != "pong":
                log.warning("atlas_tools.worker_no_pong", response=response)
                await self._reset_worker()
            else:
                self._worker_ready = True
                self._startup_count = getattr(self, "_startup_count", 0) + 1
                self._last_startup_seconds = round(
                    time.monotonic() - startup_started, 3
                )
                log.info(
                    "atlas_tools.worker_ready",
                    startup_seconds=self._last_startup_seconds,
                    startup_count=self._startup_count,
                    cold_start=self._startup_count == 1,
                )

    async def warm_up(self) -> dict:
        """Start and handshake the owned worker before latency-sensitive work."""
        if not self.available:
            return {"ready": False, "error": "Atlas unavailable", **self.worker_metrics()}
        await self._ensure_worker()
        return {"ready": bool(self._worker_ready), **self.worker_metrics()}

    def worker_metrics(self) -> dict:
        """Expose worker lifecycle latency without parsing logs."""
        return {
            "startup_count": getattr(self, "_startup_count", 0),
            "last_startup_seconds": getattr(self, "_last_startup_seconds", None),
            "worker_ready": bool(
                self._worker is not None
                and self._worker_ready
                and self._worker.returncode is None
            ),
        }

    async def _reset_worker(self):
        """Terminate and reap the current worker, then clear the reference.

        Used on a failed handshake or any desync (timeout / closed stream /
        garbage flood). Without this the old subprocess was dropped with no
        terminate()/wait() (a leak/zombie) and a stale response could remain in
        the pipe to be mis-matched to the next request."""
        proc = self._worker
        self._worker = None
        self._worker_ready = False
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.kill()
            await asyncio.wait_for(proc.wait(), timeout=5)
        except Exception:
            pass

    async def close(self):
        """Tear down the persistent worker. Call on shutdown."""
        await self._reset_worker()

    async def _send_request(self, request: dict, timeout: float = 180.0) -> dict:
        """Send a request and wait for its matching response, ignoring unrelated output."""
        if (
            self._worker is None
            or self._worker.returncode is not None
            or self._worker.stdin.is_closing()
        ):
            await self._reset_worker()
            await self._ensure_worker()
        # _ensure_worker can fail the handshake and leave the worker None; do
        # not dereference it (was an AttributeError: NoneType has no 'stdin').
        if self._worker is None:
            return {"id": request.get("id"), "error": "Atlas worker unavailable"}
        async with self._lock:
            line = json.dumps(request) + "\n"
            self._worker.stdin.write(line.encode())
            try:
                await self._worker.stdin.drain()
            except asyncio.CancelledError:
                # The request may have been partially written. A fresh worker
                # is the only safe way to avoid a late response poisoning the
                # next request on this JSONL stream.
                await self._reset_worker()
                raise

            # Skip log lines until the matching protocol response arrives.
            # Max non-JSON lines to skip prevents infinite loop if worker outputs garbage.
            max_skipped_lines = 500
            skipped = 0
            loop = asyncio.get_running_loop()
            start_time = loop.time()
            while True:
                time_left = timeout - (loop.time() - start_time)
                if time_left <= 0:
                    # Desync: the worker may still emit this request's response
                    # later, poisoning the next call. Reset so the next request
                    # gets a fresh, in-sync worker.
                    await self._reset_worker()
                    raise asyncio.TimeoutError("Timeout waiting for valid worker response")

                try:
                    response_bytes = await asyncio.wait_for(
                        self._worker.stdout.readline(), timeout=time_left
                    )
                except asyncio.TimeoutError:
                    await self._reset_worker()
                    raise
                except asyncio.CancelledError:
                    await self._reset_worker()
                    raise
                if not response_bytes:
                    error_output = await self._worker.stderr.read() if self._worker.stderr else b""
                    log.warning("atlas_tools.worker_closed", error=error_output.decode()[:500])
                    # stdout EOF — the worker is dead. Reset so the next call
                    # respawns instead of re-hitting this empty-readline branch.
                    await self._reset_worker()
                    return {"id": request.get("id"), "error": "Worker closed output stream"}

                response_str = response_bytes.decode().strip()
                if not response_str:
                    continue

                try:
                    parsed = json.loads(response_str)
                    if "id" in parsed and parsed["id"] == request.get("id"):
                        return parsed
                    # Valid JSON but wrong id — a stale/mismatched response.
                    # Count it against the skip cap so an unbounded backlog of
                    # stale valid responses can't loop forever.
                    skipped += 1
                except json.JSONDecodeError:
                    # Ignore non-JSON lines printed by native libraries (brian2, matplotlib, yt, warnings, etc.)
                    skipped += 1
                if skipped >= max_skipped_lines:
                    log.error("atlas_tools.too_many_non_json_lines", skipped=skipped)
                    await self._reset_worker()
                    return {"id": request.get("id"), "error": f"Worker emitted {skipped} unmatched lines without a valid response"}

    async def search_literature(
        self,
        query: str,
        domain: str = "medicine",
        max_results: int = 8,
    ) -> dict:
        """Search open literature sources concurrently with a global deadline. Returns papers, a support score and successful source names."""
        # Safety / misuse checks run BEFORE any network call.
        misuse_decision = _evaluate_atlas_misuse_or_fail_closed(
            operation="search_literature",
            content=query,
            domain=domain,
        )
        if not misuse_decision["allowed"]:
            return {
                "blocked": True,
                "error": "Blocked by Atlas misuse policy",
                "safety_decision": misuse_decision,
            }
        decision = _evaluate_safety_or_fail_closed(
            operation="search_literature",
            content=query,
            domain=domain,
        )
        if not decision["allowed"]:
            return {
                "blocked": True,
                "error": "Blocked by safety policy",
                "safety_decision": decision,
            }

        # Primary path: fast concurrent open-source search (no Atlas venv needed).
        primary_diagnostics = {}
        try:
            from core.literature_search import search_literature_async

            result = await search_literature_async(
                query,
                domain=domain,
                max_results=max_results,
            )
            primary_diagnostics = result
            result["score_semantics"] = "Retrieval relevance heuristic; not evidence of hypothesis truth or novelty"
            # Only fall through to the legacy path if we got literally nothing
            # AND the Atlas worker is available to try.
            if result.get("papers") or not self.available:
                return result
            log.info("atlas_tools.literature_fallback_to_atlas",
                     reason="no papers from open sources")
        except Exception as e:  # noqa: BLE001
            primary_diagnostics = {"error": type(e).__name__, "source_errors": {"primary": str(e)[:200]}}
            log.warning("atlas_tools.literature_primary_failed", error=str(e)[:200])
            if not self.available:
                return {"papers": [], "support_score": 0.0,
                        "error": f"literature search failed: {type(e).__name__}"}

        # Legacy fallback: Atlas LiteratureService via subprocess (slow).
        payload = {"query": query, "domain": domain, "max_results": max_results}
        fallback = await asyncio.get_event_loop().run_in_executor(
            None, self._run_literature_search, payload
        )
        return {**fallback, "primary_search_diagnostics": primary_diagnostics,
                "score_semantics": "Retrieval heuristic, not scientific verification"}

    async def verify_hypothesis(self, hypothesis: str, domain: str = "medicine") -> dict:
        """Compare a hypothesis with literature and return a support score and sources."""
        if not self.available:
            return {"support_score": 0, "error": "Atlas no disponible"}
        misuse_decision = _evaluate_atlas_misuse_or_fail_closed(
            operation="verify_hypothesis",
            content=hypothesis,
            domain=domain,
        )
        if not misuse_decision["allowed"]:
            return {
                "blocked": True,
                "support_score": 0,
                "error": "Blocked by Atlas misuse policy",
                "safety_decision": misuse_decision,
            }
        decision = _evaluate_safety_or_fail_closed(
            operation="verify_hypothesis",
            content=hypothesis,
            domain=domain,
        )
        if not decision["allowed"]:
            return {
                "blocked": True,
                "support_score": 0,
                "error": "Blocked by safety policy",
                "safety_decision": decision,
            }
        payload = {"hypothesis": hypothesis, "domain": domain}
        return await asyncio.get_event_loop().run_in_executor(
            None, self._run_hypothesis_verify, payload
        )

    async def run_scientific_tool(
        self, tool_name: str, tool_input: str, domain: str = "medicine"
    ) -> str:
        """Execute a specific Atlas tool and retain its evidence span."""
        with evidence_span("atlas.scientific_tool", {
            "tool_name": tool_name, "tool_input": tool_input, "domain": domain,
        }) as span:
            if not self.available:
                return span.result("Atlas no disponible")
            misuse_decision = _evaluate_atlas_misuse_or_fail_closed(
                operation="run_scientific_tool",
                content=tool_input,
                domain=domain,
                tool_name=tool_name,
            )
            if not misuse_decision["allowed"]:
                log.warning(
                    "atlas_tools.misuse_blocked",
                    tool=tool_name,
                    domain=domain,
                    rules=misuse_decision.get("matched_rules", []),
                )
                return span.result(_atlas_misuse_blocked_message(misuse_decision))
            decision = _evaluate_safety_or_fail_closed(
                operation="run_scientific_tool",
                content=tool_input,
                domain=domain,
                tool_name=tool_name,
            )
            if not decision["allowed"]:
                log.warning(
                    "atlas_tools.safety_blocked",
                    tool=tool_name,
                    domain=domain,
                    rules=decision.get("matched_rules", []),
                )
                return span.result(_blocked_message(decision))
            await self._ensure_worker()
            response = await self._send_request({
                "id": self._next_id(),
                "action": "run_tool",
                "tool_name": tool_name,
                "tool_input": tool_input,
            }, timeout=300.0)
            if "error" in response and response["error"]:
                return span.result(f"Error: {response['error']}")
            return span.result(response.get("result", ""))

    async def list_tools(self, domain: str | None = None) -> list[str]:
        """Lista herramientas disponibles en Atlas, opcionalmente filtradas por dominio."""
        if not self.available:
            return []
        await self._ensure_worker()
        response = await self._send_request({
            "id": self._next_id(),
            "action": "list_tools",
            "domain": domain,
        })
        if "error" in response and response["error"]:
            log.warning("atlas_tools.list_error", error=response["error"])
            return []
        return response.get("result", [])

    async def describe_tools(self, domain: str | None = None) -> list[dict]:
        """Return live tool names, domains, descriptions and input formats."""
        if not self.available:
            return []
        await self._ensure_worker()
        response = await self._send_request({
            "id": self._next_id(),
            "action": "describe_tools",
            "domain": domain,
        })
        if "error" in response and response["error"]:
            log.warning("atlas_tools.describe_error", error=response["error"])
            return []
        return response.get("result", [])

    def _run_subprocess(self, code: str, timeout: int = 120) -> str:
        """Ejecuta código Python en el venv de Atlas y retorna stdout."""
        env = _build_atlas_subprocess_env(
            ollama_api_key=_primary_ollama_api_key()
        )

        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write(code)
            script = f.name

        try:
            proc = subprocess.run(
                [str(ATLAS_VENV_PYTHON), script],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
                cwd=str(ATLAS_ROOT),
            )
            if proc.returncode != 0 and proc.stderr:
                return json.dumps({"error": proc.stderr[-500:], "stdout": proc.stdout[-300:]})
            return proc.stdout or "{}"
        except subprocess.TimeoutExpired:
            return json.dumps({"error": "timeout"})
        finally:
            Path(script).unlink(missing_ok=True)

    def _parse_json_output(self, out: str, default: dict | list) -> dict | list:
        """Parse Atlas JSON even when startup logs are printed before it."""
        candidates = [out]
        if ATLAS_RESULT_MARKER in out:
            candidates.insert(0, out.rsplit(ATLAS_RESULT_MARKER, 1)[-1])

        for candidate in candidates:
            candidate = candidate.strip()
            if not candidate:
                continue
            try:
                return json.loads(candidate)
            except Exception:
                pass

        return default

    def _run_literature_search(self, payload: dict) -> dict:
        request = {
            "action": "verify_hypothesis_plus",
            "topic": payload["query"],
            "domain": payload.get("domain", "medicine"),
            "k": payload.get("max_results", 8),
            "hypothesis": {
                "title": payload["query"],
                "domain": payload.get("domain", "medicine"),
            },
        }
        code = f"""
import sys, os, json, asyncio
sys.path.insert(0, {repr(str(ATLAS_ROOT))})
os.chdir({repr(str(ATLAS_ROOT))})
os.environ["ENABLE_REDIS_CACHE"] = "false"

from app.services.literature.literature_service import LiteratureService

async def main():
    svc = LiteratureService()
    result = await svc.process_request({repr(request)})
    print({repr(ATLAS_RESULT_MARKER)} + json.dumps(result, default=str))

asyncio.run(main())
"""
        out = self._run_subprocess(code, timeout=90)
        result = self._parse_json_output(out, {"papers": [], "raw": out[:500]})
        if isinstance(result, dict):
            return result
        return {"papers": [], "raw": out[:500]}

    def _run_hypothesis_verify(self, payload: dict) -> dict:
        request = {
            "action": "verify_hypothesis_plus",
            "topic": payload["hypothesis"],
            "domain": payload.get("domain", "medicine"),
            "k": 10,
            "hypothesis": {
                "title": payload["hypothesis"],
                "domain": payload.get("domain", "medicine"),
            },
        }
        code = f"""
import sys, os, json, asyncio
sys.path.insert(0, {repr(str(ATLAS_ROOT))})
os.chdir({repr(str(ATLAS_ROOT))})
os.environ["ENABLE_REDIS_CACHE"] = "false"

from app.services.literature.literature_service import LiteratureService

async def main():
    svc = LiteratureService()
    result = await svc.process_request({repr(request)})
    print({repr(ATLAS_RESULT_MARKER)} + json.dumps(result, default=str))

asyncio.run(main())
"""
        out = self._run_subprocess(code, timeout=120)
        result = self._parse_json_output(out, {"support_score": 0, "raw": out[:500]})
        if isinstance(result, dict):
            return result
        return {"support_score": 0, "raw": out[:500]}


def get_atlas_tools() -> AtlasTools:
    """Create an Atlas client for one owning component/event loop.

    ``AtlasTools`` owns an asyncio subprocess, its stream readers, and an
    ``asyncio.Lock``.  Those objects are bound to the event loop that created
    them, so a process-wide singleton is unsafe: a later ``asyncio.run`` (or a
    pytest test using a fresh loop) cannot reuse the first loop's worker.

    Callers such as ``Heartbeat`` already retain the returned instance for
    their lifetime and close it during shutdown.  Returning a fresh client here
    therefore preserves worker reuse *within* a mission without leaking
    loop-bound state *between* missions.
    """
    return AtlasTools()
