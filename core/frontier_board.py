"""Shared cross-process verified Frontier Board and external SOTA classifier."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def classify_against_sota(
    target: str,
    value: float | int,
    kind: str,
    sota_baselines: dict[str, dict[str, Any]] | None = None,
    *,
    rate: float | None = None,
    parent_rate: float | None = None,
) -> str:
    """Classify a verified scientific result against published SOTA baselines."""
    if rate is not None and parent_rate is not None and rate <= parent_rate + 1e-12:
        return "RATE_NEUTRAL_PRODUCT"

    if not sota_baselines or target not in sota_baselines:
        return "UNBENCHMARKED_VERIFIED"

    ref = sota_baselines[target]
    if kind == "lower_bound" and "lower" in ref:
        sota_low = float(ref["lower"])
        if float(value) > sota_low + 1e-12:
            return "NEW_SOTA_ADVANCE"
        if abs(float(value) - sota_low) <= 1e-12:
            return "SOTA_MATCH"
        return "BELOW_SOTA_REPRODUCTION"

    if kind == "upper_bound" and "upper" in ref:
        sota_up = float(ref["upper"])
        if float(value) < sota_up - 1e-12:
            return "NEW_SOTA_ADVANCE"
        if abs(float(value) - sota_up) <= 1e-12:
            return "SOTA_MATCH"
        return "BELOW_SOTA_REPRODUCTION"

    if kind == "exact":
        if "exact" in ref:
            return "SOTA_MATCH" if abs(float(value) - float(ref["exact"])) <= 1e-12 else "BELOW_SOTA_REPRODUCTION"
        return "SOTA_MATCH"

    return "UNBENCHMARKED_VERIFIED"


class FrontierBoard:
    """Lock-protected JSON ledger sharing verified records and refuted families across cells."""

    SCHEMA = "amy.frontier_board.v1"

    def __init__(self, path: str | Path, sota_baselines: dict[str, dict[str, Any]] | None = None):
        self.path = Path(path)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_sota = dict(sota_baselines or {})
        self._ensure_initialized()

    @contextmanager
    def _locked(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "schema": self.SCHEMA,
                "updated_utc": _utc_now(),
                "sota_baselines": dict(self._init_sota),
                "verified_records": {},
                "dead_ends": [],
            }
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if self._init_sota and not data.get("sota_baselines"):
            data["sota_baselines"] = dict(self._init_sota)
        data.setdefault("verified_records", {})
        data.setdefault("dead_ends", [])
        return data

    def _write_unlocked(self, data: dict[str, Any]) -> None:
        data["schema"] = self.SCHEMA
        data["updated_utc"] = _utc_now()
        payload = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), prefix=".frontier_", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def _ensure_initialized(self) -> None:
        with self._locked():
            if not self.path.exists():
                self._write_unlocked(self._read_unlocked())

    def snapshot(self) -> dict[str, Any]:
        with self._locked():
            return self._read_unlocked()

    def record_verified_result(
        self,
        *,
        target: str,
        value: float | int,
        kind: str,
        cell: str,
        experiment_id: str,
        verifier: str,
        verified_independently: bool,
        witness_sha256: str = "",
        lean_experiment_id: str = "",
        rate: float | None = None,
        parent_rate: float | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        """Update target record only if independently verified and strictly better than current best."""
        if not verified_independently:
            raise ValueError("Cannot promote unverified candidate to shared FrontierBoard")
        if kind not in ("lower_bound", "upper_bound", "exact"):
            raise ValueError(f"Unknown bound kind: {kind}")

        with self._locked():
            board = self._read_unlocked()
            sota = board.get("sota_baselines") or {}
            sota_status = classify_against_sota(
                target, value, kind, sota, rate=rate, parent_rate=parent_rate
            )
            records = board["verified_records"]
            rec_key = f"{target}:{kind}" if kind != "exact" else f"{target}:exact"
            existing = records.get(rec_key)
            improved = existing is None
            if existing is not None:
                prev_val = float(existing["value"])
                if kind == "lower_bound":
                    improved = float(value) > prev_val + 1e-12
                elif kind == "upper_bound":
                    improved = float(value) < prev_val - 1e-12
                else:
                    improved = True

            entry = {
                "target": target,
                "kind": kind,
                "value": value,
                "cell": cell,
                "experiment_id": experiment_id,
                "verifier": verifier,
                "verified_independently": True,
                "witness_sha256": witness_sha256,
                "lean_experiment_id": lean_experiment_id,
                "rate": rate,
                "sota_status": sota_status,
                "notes": notes,
                "updated_utc": _utc_now(),
            }
            if improved:
                records[rec_key] = entry
                self._write_unlocked(board)
            return {"accepted": improved, "sota_status": sota_status, "record": records.get(rec_key)}

    def record_dead_end(
        self,
        *,
        family: str,
        reason: str,
        cell: str,
        experiment_id: str = "",
    ) -> bool:
        """Register a refuted or exhausted strategy family so sibling cells avoid repeating it."""
        clean_family = family.strip()
        clean_reason = reason.strip()
        if not clean_family or not clean_reason:
            return False
        with self._locked():
            board = self._read_unlocked()
            for item in board["dead_ends"]:
                if item.get("family") == clean_family and item.get("reason") == clean_reason:
                    return False
            board["dead_ends"].append(
                {
                    "family": clean_family,
                    "reason": clean_reason,
                    "cell": cell,
                    "experiment_id": experiment_id,
                    "timestamp_utc": _utc_now(),
                }
            )
            self._write_unlocked(board)
            return True

    def summary_for_prompt(self, max_dead_ends: int = 12) -> dict[str, Any]:
        board = self.snapshot()
        return {
            "updated_utc": board.get("updated_utc"),
            "sota_baselines": board.get("sota_baselines", {}),
            "verified_records": board.get("verified_records", {}),
            "recent_dead_ends": (board.get("dead_ends") or [])[-max_dead_ends:],
        }
