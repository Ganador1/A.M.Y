"""
Sandbox Executor — Run experiments safely.

Executes code in an isolated environment to test hypotheses.

Isolation tiers (strongest first):
  1. Docker (use_docker: true) — network=none, memory cap, read-only host,
     ephemeral container. This is the only tier that truly contains a
     hostile script. Strongly recommended for an autonomous agent.
  2. Hardened subprocess (fallback) — runs under a dedicated temp working
     directory, drops to a minimal environment, and applies POSIX rlimits
     (CPU seconds + address-space cap) before exec. This bounds resource
     abuse and accidental host writes, but is NOT a security boundary
     against a determined attacker (no namespace/FS isolation).

Both tiers and the ``require_isolation`` gate apply to ALL languages
(python and bash alike) — bash is routed through Docker when enabled and
refused under fail-closed just like python.

`require_isolation: true` makes the executor FAIL CLOSED: if Docker is
requested but unavailable, code is refused rather than silently downgraded
to the weaker subprocess tier.
"""
import asyncio
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import structlog

log = structlog.get_logger()

# Directories A.M.Y is allowed to read/write
_ALLOWED_WRITE_DIRS = [
    Path("papers"),
    Path("data"),
    Path("sandbox/scripts"),
    Path("logs"),
]

# Blocked shell commands for safety
_BLOCKED_COMMANDS = [
    "rm -rf /", "sudo", "chmod 777", ":(){:|:&};:",
    "dd if=", "mkfs", "shutdown", "reboot", "curl | bash",
    "wget | bash", "eval $(", "> /etc", "> /usr",
]


class SandboxExecutor:
    def __init__(self, config: dict = None):
        config = config or {}
        self.max_time = config.get("max_execution_time", 300)
        self.max_memory = config.get("max_memory_mb", 2048)
        self.max_cpu_workers = max(1, int(config.get("max_cpu_workers", 1)))
        self.use_docker = config.get("use_docker", False)
        # When True, a requested-but-unavailable stronger tier is refused
        # instead of silently downgrading. Defaults to mirroring use_docker:
        # if you asked for Docker, you almost certainly meant "isolate me".
        self.require_isolation = config.get("require_isolation", self.use_docker)
        self.allow_network = config.get("allow_network", False)
        self.allow_subprocess = config.get("allow_subprocess", False)
        self.allow_sensitive_env = config.get("allow_sensitive_env", False)
        # Ensure allowed dirs exist
        for d in _ALLOWED_WRITE_DIRS:
            d.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _docker_available() -> bool:
        """True only if the docker CLI is on PATH and the daemon answers."""
        if shutil.which("docker") is None:
            return False
        try:
            proc = subprocess.run(
                ["docker", "info"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            return proc.returncode == 0
        except Exception:
            return False

    async def execute(self, code: str, language: str = "python") -> dict:
        from core.execution_evidence import evidence_span

        with evidence_span("sandbox.execute", {"code": code, "language": language,
                                              "max_time": self.max_time, "max_memory_mb": self.max_memory,
                                              "use_docker": self.use_docker}, actor="amy.sandbox") as span:
            result = await self._execute_impl(code, language)
            span.result(result)
            return result

    async def _execute_impl(self, code: str, language: str = "python") -> dict:
        """Execute code in a sandboxed environment. language: 'python' or 'bash'.

        The isolation tier (Docker vs hardened subprocess) and the
        ``require_isolation`` fail-closed gate apply uniformly to EVERY
        language. Earlier this method returned for bash before reaching the
        gate, so bash code ran on the host even with Docker/require_isolation
        configured; the gate now precedes any language-specific execution.
        """
        safety_block = self._safety_block(code, language)
        if safety_block:
            return safety_block

        # Validate Python syntax before execution
        if language == "python":
            syntax_error = self._validate_python_syntax(code)
            if syntax_error:
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": f"Syntax error in generated code: {syntax_error}",
                    "return_code": -1,
                }

        # ── Isolation gate (applies to ALL languages, bash included) ──
        if self.use_docker:
            if self._docker_available():
                return await self._execute_docker(code, language=language)
            # Docker was requested but the daemon is not reachable.
            if self.require_isolation:
                log.error("sandbox.docker_unavailable_fail_closed", language=language)
                return self._blocked_result(
                    "Docker isolation was requested but is unavailable, and "
                    "require_isolation is set — refusing to run code in the "
                    "weaker subprocess sandbox. Start Docker or set "
                    "require_isolation: false to allow the hardened-subprocess fallback."
                )
            log.warning("sandbox.docker_unavailable_downgrade_to_subprocess", language=language)

        # Hardened fallback tier, per language.
        if language == "bash":
            return await self._execute_bash(code)
        return await self._execute_subprocess(code)

    def _blocked_result(self, message: str) -> dict:
        return {
            "success": False,
            "stdout": "",
            "stderr": f"Blocked by safety policy: {message}",
            "return_code": -1,
        }

    def _sandbox_env(self) -> dict:
        """Return a minimal environment so generated code cannot read model keys."""
        allowed = {}
        for key in ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "LANG", "LC_ALL"):
            if key in os.environ:
                allowed[key] = os.environ[key]
        allowed["PYTHONNOUSERSITE"] = "1"
        allowed["MPLBACKEND"] = "Agg"
        allowed["HOME"] = str(Path("sandbox/scripts").resolve())
        allowed["TMPDIR"] = tempfile.gettempdir()
        if self.allow_sensitive_env:
            for key, value in os.environ.items():
                lowered = key.lower()
                if any(marker in lowered for marker in ("api_key", "token", "password", "secret")):
                    allowed[key] = value
        return allowed

    def _safety_block(self, code: str, language: str) -> dict | None:
        """Shared policy gate before any generated code reaches the host process."""
        static_reason = self._static_sandbox_policy_violation(code, language)
        if static_reason:
            return self._blocked_result(static_reason)

        try:
            from core.safety_kernel import blocked_message, evaluate_safety

            decision = evaluate_safety(
                operation=f"sandbox.execute.{language}",
                content=code,
                domain="sandbox",
            )
        except Exception as exc:
            return self._blocked_result(f"safety kernel unavailable: {exc}")

        if not decision.allowed:
            return self._blocked_result(blocked_message(decision))
        return None

    def _static_sandbox_policy_violation(self, code: str, language: str) -> str | None:
        lowered = code.lower()

        secret_markers = (
            "secrets_",
            "private.key",
            "ed25519_private",
            "id_rsa",
            "api_key",
            "password",
            "token",
        )
        secret_file_re = re.compile(
            r"((?<![\w])\.(?:env|secrets)(?![\w])|secrets[_\-.]|private\.key|ed25519_private|id_rsa)"
        )
        if not self.allow_sensitive_env:
            if re.search(r"\b(env\s*\|?\s*grep|printenv)\b", lowered):
                return "sandbox code attempted to read sensitive environment variables"
            bulk_env = re.search(
                r"(\bos\.environ\.(?:items|keys|values|copy)\b|(?:dict|list|print|repr)\(\s*os\.environ\s*\))",
                lowered,
            )
            if bulk_env:
                return "sandbox code attempted to read sensitive environment variables"
            for line in lowered.splitlines():
                if re.search(r"\b(os\.environ|os\.getenv)\b", line) and (
                    any(marker in line for marker in secret_markers) or secret_file_re.search(line)
                ):
                    return "sandbox code attempted to read sensitive environment variables"
            if secret_file_re.search(lowered):
                return "sandbox code attempted to read local secret material"

        if not self.allow_network and re.search(
            r"\b(import\s+(requests|httpx|aiohttp|socket|urllib|ftplib|smtplib)|from\s+(requests|httpx|aiohttp|socket|urllib)|curl\s+|wget\s+)",
            lowered,
        ):
            return "network access is disabled for sandbox experiments"

        # NOTE: this regex is a best-effort HINT, not a security boundary —
        # source-pattern matching can always be evaded (string-building an
        # import, base64, etc.). The real boundary is OS isolation (Docker
        # --network=none + dropped caps, or seccomp on the subprocess tier).
        # We still widen it to catch the obvious dynamic-import escapes that
        # previously slipped past (importlib.import_module, runpy, ctypes).
        # The dynamic-import names are anchored to an import/call context so we
        # don't false-positive on identifiers that merely contain them (e.g. a
        # column named runpy_score or a var my_ctypes_helper).
        if not self.allow_subprocess and re.search(
            r"(import\s+(subprocess|importlib|runpy|ctypes)"
            r"|from\s+(subprocess|importlib|runpy|ctypes)\b"
            r"|importlib\.|\.import_module\(|runpy\.|ctypes\."
            r"|os\.system|popen\(|pty\.|\b(?:__builtins__|builtins)\b"
            r"|(?<!def )(?<![.\w])(?:exec|eval|__import__)\()",
            lowered,
        ):
            return "subprocess and dynamic code execution are disabled in sandbox experiments"

        if language == "bash":
            for blocked in _BLOCKED_COMMANDS:
                if blocked in lowered:
                    return f"script contains forbidden pattern '{blocked}'"
        return None

    def _validate_python_syntax(self, code: str) -> str | None:
        """Validate Python syntax. Returns error message if invalid, None if valid."""
        try:
            compile(code, "<generated_experiment>", "exec")
            return None
        except SyntaxError as e:
            return f"Line {e.lineno}: {e.msg} — {e.text.strip() if e.text else ''}"
        except Exception as e:
            return str(e)

    async def _execute_bash(self, script: str) -> dict:
        """Execute a bash script with safety checks."""
        # Defense-in-depth guard for direct private calls.
        script_lower = script.lower()
        for blocked in _BLOCKED_COMMANDS:
            if blocked in script_lower:
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": f"Blocked: script contains forbidden pattern '{blocked}'",
                    "return_code": -1,
                }

        # Throwaway working directory — the child's cwd, so relative writes
        # (e.g. `echo x > core/safety_kernel.py`) land here instead of in the
        # repo. This mirrors the Python tier's _execute_subprocess hardening;
        # the bash path previously ran with cwd=repo-root and could clobber
        # tracked files.
        run_dir = Path(tempfile.mkdtemp(prefix="amy_sbx_"))
        script_path = run_dir / "experiment.sh"
        script_path.write_text("#!/bin/bash\nset -e\n" + script, encoding="utf-8")
        script_path.chmod(0o700)

        proc = None
        communication_task = None
        stdout = stderr = None
        # rlimit preexec (CPU/address-space cap) is POSIX-only; mirror the
        # Python tier so a runaway bash loop is bounded, not just wall-clocked.
        preexec = self._rlimit_preexec if os.name == "posix" else None
        try:
            proc = await asyncio.create_subprocess_exec(
                "bash", str(script_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(run_dir),
                env=self._sandbox_env(),
                preexec_fn=preexec,
            )
            communication_task = asyncio.create_task(proc.communicate())
            stdout, stderr = await asyncio.wait_for(
                asyncio.shield(communication_task), timeout=self.max_time
            )
            result_files = {}
            for fname in ("frontier_candidate.json", "frontier_dead_end.json"):
                fpath = run_dir / fname
                if fpath.is_file():
                    try:
                        max_bytes = 8_388_608 if fname == "frontier_candidate.json" else 524_288
                        if fpath.stat().st_size <= max_bytes:
                            result_files[fname] = fpath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        pass

            retained = self._retain_output(stdout, stderr, run_dir)
            return {
                **retained,
                "success": proc.returncode == 0,
                "stdout": stdout.decode("utf-8", errors="ignore")[:5000],
                "stderr": stderr.decode("utf-8", errors="ignore")[:2000],
                "return_code": proc.returncode,
                "result_files": result_files,
            }
        except asyncio.TimeoutError:
            await self._terminate(proc)
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Bash script timed out after {self.max_time}s",
                "return_code": -1,
            }
        except asyncio.CancelledError:
            await self._terminate(proc)
            raise
        except Exception as e:
            await self._terminate(proc)
            return {"success": False, "stdout": "", "stderr": str(e), "return_code": -1}
        finally:
            if stdout is None:
                await self._retain_interrupted_output(communication_task, run_dir)
            shutil.rmtree(run_dir, ignore_errors=True)

    def _rlimit_preexec(self):
        """Apply POSIX resource limits in the child before exec.

        Bounds CPU time and (where the OS honours it) total address space so
        a runaway or hostile script cannot exhaust the host.

        Platform note: Linux enforces both RLIMIT_CPU and RLIMIT_AS. macOS
        (Darwin) enforces RLIMIT_CPU but does NOT allow lowering RLIMIT_AS
        (setrlimit raises / is ignored), so memory is only truly capped under
        Docker on macOS. Each limit is best-effort: an unsupported one is
        skipped rather than failing the run. Runs in the forked child, so it
        must not touch self/async state.
        """
        cpu = int(self.max_time) * self.max_cpu_workers + 15  # grace over multi-worker wall-clock timeout
        mem_bytes = int(self.max_memory) * 1024 * 1024
        limits = [(resource.RLIMIT_CPU, cpu)]
        if sys.platform != "darwin":  # RLIMIT_AS is unenforceable on macOS
            limits.append((resource.RLIMIT_AS, mem_bytes))
        for res, soft in limits:
            try:
                resource.setrlimit(res, (soft, soft))
            except (ValueError, OSError):
                pass

    @staticmethod
    def _process_tree_rss_mb(root_pid: int) -> float:
        """Return combined RSS in MB for root_pid and its descendants (best-effort)."""
        try:
            proc = subprocess.run(
                ["ps", "-axo", "pid=,ppid=,rss="],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if proc.returncode != 0:
                return 0.0
            children: dict[int, list[int]] = {}
            rss_kb: dict[int, int] = {}
            for line in proc.stdout.splitlines():
                parts = line.split()
                if len(parts) < 3:
                    continue
                try:
                    pid, ppid, kb = int(parts[0]), int(parts[1]), int(parts[2])
                except ValueError:
                    continue
                rss_kb[pid] = kb
                children.setdefault(ppid, []).append(pid)
            total_kb = 0
            stack = [root_pid]
            seen = set()
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                total_kb += rss_kb.get(cur, 0)
                stack.extend(children.get(cur, ()))
            return total_kb / 1024.0
        except Exception:
            return 0.0

    async def _execute_subprocess(self, code: str) -> dict:
        """Execute in a hardened subprocess: isolated cwd + rlimits + timeout.

        This is the FALLBACK tier (use_docker: false). It is not a security
        boundary, but it (a) runs in a throwaway working directory so a
        script writing to a relative path cannot clobber the repo, and
        (b) caps CPU and memory via rlimits (plus RSS watchdog on macOS).
        """
        # Throwaway working directory — the child's cwd, so relative writes
        # land here instead of in the repo (this is what previously allowed
        # a generated script to overwrite core/ via open("core/...","w")).
        run_dir = Path(tempfile.mkdtemp(prefix="amy_sbx_"))
        script_path = run_dir / "experiment.py"
        script_path.write_text(code, encoding="utf-8")

        proc = None
        communication_task = None
        rss_task = None
        rss_exceeded: list[float] = []
        stdout = stderr = None
        # rlimit preexec is POSIX-only; skip on platforms without fork.
        preexec = self._rlimit_preexec if os.name == "posix" else None
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(script_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._sandbox_env(),
                cwd=str(run_dir),
                preexec_fn=preexec,
                start_new_session=True,  # own process group: _terminate kills forked helpers too
            )
            communication_task = asyncio.create_task(proc.communicate())

            async def _watch_rss():
                while proc.returncode is None:
                    rss_mb = self._process_tree_rss_mb(proc.pid)
                    if rss_mb > float(self.max_memory):
                        rss_exceeded.append(rss_mb)
                        await self._terminate(proc)
                        return
                    await asyncio.sleep(0.25)

            if sys.platform == "darwin" and self.max_memory > 0:
                rss_task = asyncio.create_task(_watch_rss())

            stdout, stderr = await asyncio.wait_for(
                asyncio.shield(communication_task),
                timeout=self.max_time,
            )

            if rss_exceeded:
                peak_mb = rss_exceeded[0]
                return {
                    "success": False,
                    "stdout": stdout.decode("utf-8", errors="ignore")[:5000] if stdout else "",
                    "stderr": f"Execution killed: RSS exceeded max_memory_mb ({peak_mb:.0f} MB > {self.max_memory} MB)",
                    "return_code": -9,
                }

            result_files = {}
            for fname in ("frontier_candidate.json", "frontier_dead_end.json"):
                fpath = run_dir / fname
                if fpath.is_file():
                    try:
                        max_bytes = 8_388_608 if fname == "frontier_candidate.json" else 524_288
                        if fpath.stat().st_size <= max_bytes:
                            result_files[fname] = fpath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        pass

            retained = self._retain_output(stdout, stderr, run_dir)
            return {
                **retained,
                "success": proc.returncode == 0,
                "stdout": stdout.decode("utf-8", errors="ignore")[:5000],
                "stderr": stderr.decode("utf-8", errors="ignore")[:2000],
                "return_code": proc.returncode,
                "result_files": result_files,
            }
        except asyncio.TimeoutError:
            await self._terminate(proc)
            # Keep what the script printed and wrote before it was killed (run-03 lost the whole
            # output of ~60 timed-out searches, including their best states).
            partial_out = partial_err = b""
            got_partial = False
            if communication_task is not None:
                try:
                    partial_out, partial_err = await asyncio.wait_for(asyncio.shield(communication_task), timeout=15)
                    got_partial = True
                except Exception:
                    partial_out = partial_err = b""
            partial_out = partial_out or b""
            partial_err = partial_err or b""
            if got_partial:
                stdout, stderr = partial_out, partial_err  # the finally block must not retain them a second time
            result_files = {}
            for fname in ("frontier_candidate.json", "frontier_dead_end.json"):
                fpath = run_dir / fname
                try:
                    max_bytes = 8_388_608 if fname == "frontier_candidate.json" else 524_288
                    if fpath.is_file() and fpath.stat().st_size <= max_bytes:
                        result_files[fname] = fpath.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    pass
            retained = {}
            if got_partial:
                try:
                    retained = self._retain_output(partial_out, partial_err, run_dir)
                except Exception:
                    retained = {}
            return {
                **retained,
                "success": False,
                "stdout": partial_out.decode("utf-8", errors="ignore")[-5000:],
                "stderr": (f"Execution timed out after {self.max_time}s (partial output kept)\n"
                           + partial_err.decode("utf-8", errors="ignore")[-1500:]),
                "return_code": -1,
                "timed_out": True,
                "result_files": result_files,
            }
        except asyncio.CancelledError:
            await self._terminate(proc)
            raise
        except Exception as e:
            await self._terminate(proc)
            return {
                "success": False,
                "stdout": "",
                "stderr": str(e),
                "return_code": -1,
            }
        finally:
            if rss_task is not None and not rss_task.done():
                rss_task.cancel()
                try:
                    await rss_task
                except asyncio.CancelledError:
                    pass
            if stdout is None:
                await self._retain_interrupted_output(communication_task, run_dir)
            shutil.rmtree(run_dir, ignore_errors=True)

    @staticmethod
    async def _terminate(proc) -> None:
        """Kill a subprocess and reap it so it cannot linger as a zombie."""
        if proc is None or proc.returncode is not None:
            return
        try:
            import signal as _signal
            os.killpg(proc.pid, _signal.SIGKILL)  # whole group (forked solvers, helpers)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            proc.kill()
            await asyncio.wait_for(proc.wait(), timeout=5)
        except Exception:
            pass

    async def _execute_docker(self, code: str, language: str = "python") -> dict:
        """Execute in a Docker container for stronger isolation.

        Creates a temporary work directory, mounts it into the container,
        installs common scientific packages, and runs the code.
        Output files written to /work are preserved in the host directory.
        """
        import shutil
        import uuid

        work_dir = Path("sandbox/scripts/docker_work") / str(uuid.uuid4())
        work_dir.mkdir(parents=True, exist_ok=True)

        ext = ".py" if language == "python" else ".sh"
        script_name = f"script{ext}"
        script_path = work_dir / script_name

        # Prepend a small preamble so the script can find its own directory
        if language == "python":
            preamble = "import os\nos.chdir('/work')\n"
            script_path.write_text(preamble + code, encoding="utf-8")
        else:
            script_path.write_text("#!/bin/bash\ncd /work\nset -e\n" + code, encoding="utf-8")

        image = "amy-sandbox:latest"
        container_name = f"amy-sandbox-{uuid.uuid4().hex}"
        image_id = "unknown"
        try:
            inspected = subprocess.run(
                ["docker", "image", "inspect", image, "--format={{.Id}}"],
                capture_output=True,
                check=False,
                text=True,
                timeout=3,
            )
            image_id = inspected.stdout.strip() or "unknown"
        except (OSError, subprocess.SubprocessError):
            pass

        if language == "python":
            cmd = ["python", "/work/script.py"]
        else:
            cmd = ["bash", "/work/script.sh"]

        proc = None
        communication_task = None
        stdout = stderr = None
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "run", "--rm", "--name", container_name,
                f"--memory={self.max_memory}m",
                "--cpus=1",
                "--pids-limit=128",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--read-only",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
                "--network=none",
                "--env", "PYTHONNOUSERSITE=1",
                "--env", "MPLBACKEND=Agg",
                "-v", f"{work_dir.resolve()}:/work",
                "--workdir", "/work",
                image,
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            communication_task = asyncio.create_task(proc.communicate())
            stdout, stderr = await asyncio.wait_for(
                asyncio.shield(communication_task),
                timeout=self.max_time,
            )

            # Collect any result files produced by the script
            result_files = {}
            for f in work_dir.iterdir():
                if f.name == script_name:
                    continue
                try:
                    result_files[f.name] = f.read_text(encoding="utf-8", errors="ignore")[:10000]
                except Exception:
                    pass

            retained = self._retain_output(stdout, stderr, work_dir)
            return {
                **retained,
                "success": proc.returncode == 0,
                "stdout": stdout.decode("utf-8", errors="ignore")[:5000],
                "stderr": stderr.decode("utf-8", errors="ignore")[:2000],
                "return_code": proc.returncode,
                "image": image,
                "image_id": image_id,
                "work_dir": str(work_dir),
                "result_files": result_files,
            }
        except asyncio.TimeoutError:
            await self._terminate_docker(container_name, proc)
            return {
                "success": False,
                "stdout": "",
                "stderr": "Docker timeout",
                "return_code": -1,
                "image": image,
                "image_id": image_id,
                "work_dir": str(work_dir),
            }
        except asyncio.CancelledError:
            await self._terminate_docker(container_name, proc)
            raise
        except Exception as e:
            if proc is not None:
                await self._terminate_docker(container_name, proc)
            return {"success": False, "stdout": "", "stderr": str(e), "return_code": -1, "work_dir": str(work_dir)}
        finally:
            if stdout is None:
                await self._retain_interrupted_output(communication_task, work_dir)
            # Clean up the work directory after a short grace period
            try:
                shutil.rmtree(work_dir, ignore_errors=True)
            except Exception:
                pass

    def _retain_output(self, stdout: bytes, stderr: bytes, directory: Path) -> dict:
        """Retain exact bytes before display truncation or workdir deletion."""
        from core.execution_evidence import current_evidence, record_bytes, record_event

        run = current_evidence()
        if run is None:
            return {}
        files = {}
        omitted = []
        total = 0
        for path in sorted(directory.rglob("*")):
            relative = str(path.relative_to(directory))
            if path.is_symlink():
                omitted.append({"path": relative, "reason": "symlink"})
                continue
            if not path.is_file():
                continue
            size = path.stat().st_size
            if size + total > 64 * 1024 * 1024:
                omitted.append({"path": relative, "reason": "64 MiB file capture budget"})
                continue
            content = path.read_bytes()
            total += len(content)
            files[relative] = record_bytes(relative, content)
        retained = {"stdout": record_bytes("stdout.bin", stdout),
                    "stderr": record_bytes("stderr.bin", stderr), "files": files,
                    "omitted_files": omitted,
                    "display_limits": {"stdout_characters": 5000, "stderr_characters": 2000}}
        record_event("sandbox.output", retained, actor="amy.sandbox")
        if omitted:
            run.mark_incomplete("sandbox result files omitted; see sandbox.output")
        return {"execution_evidence": retained}

    async def _retain_interrupted_output(self, task, directory):
        from core.execution_evidence import current_evidence

        if task is None:
            return
        try:
            stdout, stderr = await asyncio.wait_for(asyncio.shield(task), timeout=5)
            self._retain_output(stdout, stderr, directory)
        except (Exception, asyncio.CancelledError):
            task.cancel()
            run = current_evidence()
            if run is not None:
                run.mark_incomplete("sandbox pipes could not be fully retained after interruption")

    async def _terminate_docker(self, container_name: str, proc) -> None:
        """Stop this experiment's container as well as its Docker CLI process."""
        # Killing only the CLI can leave the container consuming CPU/RAM. Target
        # its unique name on timeout, cancellation, and transport failures alike.
        cleanup = None
        try:
            cleanup = await asyncio.create_subprocess_exec(
                "docker", "kill", container_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(cleanup.wait(), timeout=5)
        except (OSError, asyncio.TimeoutError):
            await self._terminate(cleanup)
        finally:
            await self._terminate(proc)
