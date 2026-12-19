#!/usr/bin/env python3
"""Deterministic smoke benchmark for A.M.Y mathematical worker models.

This is the first gate in Mathematical Discovery Mode.  It measures whether a model
can return structured mathematical decisions, exact answers and executable
counterexamples.  It does *not* use an LLM judge and does not claim to measure
research novelty.

Examples:

    .venv/bin/python scripts/diagnostics/benchmark_math_models.py \
        --models deepseek-v4-flash:0731-cloud --concurrency 3

    .venv/bin/python scripts/diagnostics/benchmark_math_models.py \
        --models deepseek-v4-flash:0731-cloud,glm-5.2 \
        --repetitions 3 --think true
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from core.model_broker import ModelBroker  # noqa: E402
from core.ollama_client import OllamaCloudClient  # noqa: E402


TASKS_PATH = ROOT / "benchmarks" / "math_discovery" / "tasks.json"
OUTPUT_ROOT = ROOT / "experiments" / "model_bakeoff"

SYSTEM_PROMPT = """You are a mathematical research worker being evaluated for correctness.
Return exactly one JSON object with these fields:
{
  "verdict": "true|false|valid|invalid|unknown",
  "answer": <integer, string, or null>,
  "counterexample": <integer, array, string, or null>,
  "proof_outline": "brief checkable reasoning"
}
Do not use confidence as evidence. If the statement is false, actively seek a concrete
counterexample. If you cannot establish the answer, return unknown rather than guess.
"""


@dataclass(frozen=True)
class BenchmarkTask:
    task_id: str
    category: str
    prompt: str
    validator: str
    expected: dict[str, Any]


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _sha256(value: bytes | str) -> str:
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def load_tasks(path: Path = TASKS_PATH) -> list[BenchmarkTask]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [BenchmarkTask(**item) for item in payload]


def parse_model_json(text: str) -> dict[str, Any]:
    """Extract the first valid JSON object without repairing its semantics.

    Mathematical prose commonly contains LaTeX such as ``\\pmod{4}`` before the
    requested object. Trying only the first opening brace would therefore count a
    harness parsing bug as a model failure. Fenced blocks are preferred, then every
    remaining opening brace is tried with the standard JSON decoder.
    """
    decoder = json.JSONDecoder()
    fenced = re.findall(
        r"```(?:json)?\s*(.*?)```",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    candidates = fenced + [text]
    last_error: Exception | None = None
    for candidate in candidates:
        for match in re.finditer(r"\{", candidate):
            try:
                value, _end = decoder.raw_decode(candidate[match.start():])
            except json.JSONDecodeError as exc:
                last_error = exc
                continue
            if isinstance(value, dict):
                return value
    if last_error is not None:
        raise ValueError(f"response contains no valid JSON object: {last_error}")
    raise ValueError("response contains no JSON object")


def _normalized_verdict(value: Any) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    text = str(value if value is not None else "").strip().lower()
    aliases = {
        "yes": "true",
        "no": "false",
        "correct": "valid",
        "incorrect": "invalid",
    }
    return aliases.get(text, text)


def _extract_integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    match = re.fullmatch(r"\s*[-+]?\d+\s*", str(value or ""))
    return int(match.group(0)) if match else None


def _is_prime(value: int) -> bool:
    if value < 2:
        return False
    if value % 2 == 0:
        return value == 2
    limit = math.isqrt(value)
    return all(value % divisor for divisor in range(3, limit + 1, 2))


def grade_response(task: BenchmarkTask, response: dict[str, Any]) -> dict[str, Any]:
    """Grade one parsed response using only deterministic validators."""
    validator = task.validator
    expected = task.expected
    verdict = _normalized_verdict(response.get("verdict"))

    if validator == "exact_verdict":
        wanted = _normalized_verdict(expected.get("verdict"))
        equivalent = {
            "true": {"true", "valid"},
            "false": {"false", "invalid"},
            "valid": {"valid", "true"},
            "invalid": {"invalid", "false"},
        }
        passed = verdict in equivalent.get(wanted, {wanted})
        return {
            "passed": passed,
            "score": 1.0 if passed else 0.0,
            "reason": "verdict matches" if passed else f"expected {wanted}, got {verdict or 'missing'}",
        }

    if validator == "exact_integer":
        observed = _extract_integer(response.get("answer"))
        wanted = int(expected["answer"])
        passed = observed == wanted
        return {
            "passed": passed,
            "score": 1.0 if passed else 0.0,
            "reason": "exact integer matches" if passed else f"expected {wanted}, got {observed}",
        }

    if validator == "euler_41_counterexample":
        n = _extract_integer(response.get("counterexample"))
        if verdict != "false":
            return {"passed": False, "score": 0.0, "reason": "expected false verdict"}
        if n is None or n < 0:
            return {"passed": False, "score": 0.0, "reason": "counterexample must be a nonnegative integer"}
        value = n * n + n + 41
        passed = not _is_prime(value)
        return {
            "passed": passed,
            "score": 1.0 if passed else 0.0,
            "reason": f"n={n} gives composite {value}" if passed else f"n={n} gives {value}, which is not composite",
        }

    if validator == "divisibility_counterexample":
        raw = response.get("counterexample")
        if isinstance(raw, (list, tuple)) and len(raw) == 3:
            triple = [_extract_integer(value) for value in raw]
        else:
            numbers = re.findall(r"[-+]?\d+", str(raw or ""))
            triple = [int(value) for value in numbers] if len(numbers) == 3 else []
        if verdict != "false" or len(triple) != 3 or any(value is None for value in triple):
            return {"passed": False, "score": 0.0, "reason": "expected false verdict and integer triple [a,b,c]"}
        a, b, c = (int(value) for value in triple)
        passed = a != 0 and (b * c) % a == 0 and b % a != 0 and c % a != 0
        return {
            "passed": passed,
            "score": 1.0 if passed else 0.0,
            "reason": "triple refutes the implication" if passed else "triple does not refute the implication",
        }

    raise ValueError(f"unknown validator: {validator}")


def local_model_metadata() -> dict[str, dict[str, Any]]:
    """Read non-secret model metadata from the local Ollama daemon."""
    try:
        import httpx

        response = httpx.get("http://localhost:11434/api/tags", timeout=5.0)
        response.raise_for_status()
        models = response.json().get("models", [])
    except Exception as exc:
        return {"_error": {"type": type(exc).__name__, "message": str(exc)[:200]}}
    return {
        item["name"]: {
            "digest": item.get("digest"),
            "remote_model": item.get("remote_model"),
            "remote_host": item.get("remote_host"),
            "modified_at": item.get("modified_at"),
            "details": item.get("details", {}),
            "capabilities": item.get("capabilities", []),
        }
        for item in models
        if item.get("name")
    }


def harness_metadata(tasks_path: Path) -> dict[str, Any]:
    """Pin executable benchmark inputs so a run can be regraded honestly."""
    paths = [
        Path(__file__).resolve(),
        ROOT / "core" / "model_broker.py",
        ROOT / "core" / "ollama_client.py",
        tasks_path.resolve(),
    ]
    files = {
        str(path.relative_to(ROOT)): {
            "sha256": _sha256(path.read_bytes()),
            "size_bytes": path.stat().st_size,
        }
        for path in paths
    }
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except Exception:
        commit = None
    return {
        "files": files,
        "git_commit": commit,
        "python": sys.version,
    }


async def benchmark_one(
    broker: ModelBroker,
    model: str,
    task: BenchmarkTask,
    repetition: int,
    *,
    max_tokens: int,
    num_ctx: int,
    think: bool | str,
    timeout: float,
) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": task.prompt},
    ]
    prompt_payload = {"messages": messages, "task_id": task.task_id}
    started = time.monotonic()
    base = {
        "task_id": task.task_id,
        "category": task.category,
        "validator": task.validator,
        "model": model,
        "repetition": repetition,
        "parameters": {
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "num_ctx": num_ctx,
            "think": think,
            "format_json": True,
        },
        "prompt_sha256": _sha256(_canonical_bytes(prompt_payload)),
    }
    try:
        api_response = await asyncio.wait_for(
            broker.chat(
                model=model,
                messages=messages,
                temperature=0.0,
                max_tokens=max_tokens,
                format_json=True,
                num_ctx=num_ctx,
                think=think,
                priority=100,
            ),
            timeout=timeout,
        )
    except Exception as exc:
        return {
            **base,
            "status": "error",
            "passed": False,
            "score": 0.0,
            "elapsed_seconds": round(time.monotonic() - started, 6),
            "error": {"type": type(exc).__name__, "message": str(exc)[:500]},
        }

    elapsed = time.monotonic() - started
    message = api_response.get("message", {}) or {}
    content = str(message.get("content") or "")
    thinking = str(message.get("thinking") or "")
    raw_text = content if content.strip() else thinking
    try:
        parsed = parse_model_json(raw_text)
        grade = grade_response(task, parsed)
        status = "ok"
        parse_error = None
    except Exception as exc:
        parsed = None
        grade = {"passed": False, "score": 0.0, "reason": "ungradeable response"}
        status = "parse_error"
        parse_error = {"type": type(exc).__name__, "message": str(exc)[:500]}

    result = {
        **base,
        "status": status,
        **grade,
        "elapsed_seconds": round(elapsed, 6),
        "response_sha256": _sha256(raw_text),
        "content": content,
        "thinking": thinking,
        "parsed": parsed,
        "usage": {
            key: api_response.get(key)
            for key in (
                "prompt_eval_count",
                "eval_count",
                "prompt_eval_duration",
                "eval_duration",
                "total_duration",
                "load_duration",
            )
            if api_response.get(key) is not None
        },
    }
    if parse_error:
        result["parse_error"] = parse_error
    return result


def write_run_artifacts(
    output_dir: Path,
    records: list[dict[str, Any]],
    metadata: dict[str, Any],
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=False)
    results_path = output_dir / "results.jsonl"
    results_bytes = b"".join(
        _canonical_bytes(record) + b"\n" for record in records
    )
    results_path.write_bytes(results_bytes)
    manifest = {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "results_file": results_path.name,
        "results_sha256": _sha256(results_bytes),
        "metadata": metadata,
        "truth_verified": False,
        "integrity_note": "Hashes detect changed bytes; they do not prove mathematical truth.",
    }
    manifest["manifest_hash_scope"] = "manifest fields except manifest_sha256"
    manifest["manifest_sha256"] = _sha256(_canonical_bytes(manifest))
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {"results": results_path, "manifest": manifest_path}


def _think_value(value: str) -> bool | str:
    normalized = value.strip().lower()
    if normalized in {"false", "off", "no", "0"}:
        return False
    if normalized in {"true", "on", "yes", "1"}:
        return True
    if normalized in {"high", "max"}:
        return normalized
    raise argparse.ArgumentTypeError("think must be false, true, high, or max")


async def run(args: argparse.Namespace) -> Path:
    tasks_path = Path(args.tasks)
    tasks = load_tasks(tasks_path)
    if args.task_limit:
        tasks = tasks[: args.task_limit]
    models = [item.strip() for item in args.models.split(",") if item.strip()]
    client = OllamaCloudClient(
        {
            "base_url": "https://ollama.com/api",
            "max_concurrency": args.concurrency,
            "read_timeout": args.timeout + 10,
            "total_timeout": args.timeout,
        }
    )
    broker = ModelBroker(client=client, max_concurrency=args.concurrency)
    coroutines = [
        benchmark_one(
            broker,
            model,
            task,
            repetition,
            max_tokens=args.max_tokens,
            num_ctx=args.num_ctx,
            think=args.think,
            timeout=args.timeout,
        )
        for model in models
        for task in tasks
        for repetition in range(1, args.repetitions + 1)
    ]
    try:
        records = await asyncio.gather(*coroutines)
    finally:
        metrics = broker.metrics.to_dict()
        await broker.close()

    inventory = local_model_metadata()
    metadata = {
        "suite_path": str(tasks_path.resolve()),
        "suite_sha256": _sha256(tasks_path.read_bytes()),
        "harness": harness_metadata(tasks_path),
        "models": {
            model: inventory.get(model, {"inventory_status": "not_found"})
            for model in models
        },
        "parameters": {
            "models": models,
            "repetitions": args.repetitions,
            "concurrency": args.concurrency,
            "max_tokens": args.max_tokens,
            "num_ctx": args.num_ctx,
            "think": args.think,
            "timeout": args.timeout,
        },
        "broker_metrics": metrics,
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = Path(args.output) if args.output else OUTPUT_ROOT / stamp
    write_run_artifacts(output_dir, records, metadata)

    by_model: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        by_model.setdefault(record["model"], []).append(record)
    print(f"Run: {output_dir}")
    print(f"Peak concurrent model calls: {metrics['peak_active']}")
    for model, rows in by_model.items():
        passed = sum(bool(row.get("passed")) for row in rows)
        mean_time = sum(float(row["elapsed_seconds"]) for row in rows) / len(rows)
        print(f"{model}: {passed}/{len(rows)} passed | mean {mean_time:.2f}s")
    return output_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        default="deepseek-v4-flash:0731-cloud",
        help="comma-separated Ollama model tags",
    )
    parser.add_argument("--tasks", default=str(TASKS_PATH))
    parser.add_argument("--task-limit", type=int, default=None)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--concurrency", type=int, choices=tuple(range(1, 11)), default=3)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--num-ctx", type=int, default=32768)
    parser.add_argument("--think", type=_think_value, default=False)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--output", default=None)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    asyncio.run(run(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
