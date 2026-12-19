"""Code-writing front end for the sealed ML architecture laboratory.

AMY writes a small, executable Python architecture program in a per-run
workspace.  The language is deliberately capability-free: only ``graph`` and
``node`` constructor calls are accepted.  Candidate code can change topology,
operators and widths, while data loading, training, scoring and test access
remain trusted code outside the writable workspace.
"""
from __future__ import annotations

import ast
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

from . import ml_architecture_lab as lab
from .ml_evolution_graph import validate

MAX_SOURCE_BYTES = 16384

# A code-authoring pilot needs enough edit/evaluate cycles to observe recovery,
# while remaining small enough for three independent sessions on this CPU.
CODE_PROTOCOL = os.getenv("AMY_ML_CODE_PROTOCOL")
CODE_ARM = os.getenv("AMY_ML_CODE_ARM", "open_no_literature")
SCHEMA = ({"pilot-v2": "amy.ml_code_architecture_lab.v2",
           "pilot-v3": "amy.ml_code_architecture_lab.experimental.v1"}.get(
              CODE_PROTOCOL, "amy.ml_code_architecture_lab.v1"))
if CODE_PROTOCOL in {"pilot-v1", "pilot-v2", "pilot-v3"}:
    lab.SCHEMA = "amy.ml_architecture_lab.code-pilot.v1"
    lab.PROTOCOL.update(schema=lab.SCHEMA, min_trials=12, max_trials=16,
                        max_attempts=22, promotions=3, min_lineage_depth=2,
                        min_descendants=8, plateau_window=5,
                        control_reserve_seconds=10800,
                        code_authoring_protocol=CODE_PROTOCOL)
    lab.PROTOCOL["control"] = "same number of distinct graph screenings and three confirmations; random top-screened promotion"
if CODE_PROTOCOL == "pilot-v2":
    lab.SCHEMA = "amy.ml_architecture_lab.code-pilot.v2"
    lab.PROTOCOL.update(schema=lab.SCHEMA, screen_epochs=4, confirm_epochs=12,
                        control_reserve_seconds=7200,
                        selection_parameter_cap=30000 if CODE_ARM == "efficient" else None,
                        selection=("maximum mean confirmation validation accuracy among candidates with <=30000 parameters, "
                                   "tie fewer parameters then id" if CODE_ARM == "efficient" else
                                   "maximum mean confirmation validation accuracy, tie fewer parameters then id"))
if CODE_PROTOCOL == "pilot-v3":
    lab.SCHEMA = "amy.ml_architecture_lab.code-experimental.v1"
    lab.PROTOCOL.update(schema=lab.SCHEMA, min_trials=18, max_trials=24, max_attempts=34,
                        promotions=4, min_lineage_depth=3, min_descendants=12, plateau_window=6,
                        screen_epochs=4, confirm_epochs=16, control_reserve_seconds=7200,
                        selection_parameter_cap=None, required_distinct_expanded_operators=2,
                        selection="maximum mean confirmation validation accuracy, tie fewer parameters then id",
                        code_authoring_protocol=CODE_PROTOCOL)
    lab.PROTOCOL["control"] = "same number of constrained graph screenings and four confirmations; random top-screened promotion"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def _code_lock(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    handle = (root / ".code.lock").open("a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    try:
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def _node(**kwargs):
    return kwargs


def _graph(**kwargs):
    return {"family": "graph", **kwargs}


def compile_candidate(source: str) -> dict:
    """Compile a capability-free Python architecture program."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty string")
    raw = source.encode("utf-8")
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("candidate source exceeds 16384 bytes")
    tree = ast.parse(source, filename="candidate.py", mode="exec")
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Assign):
        raise ValueError("candidate.py must contain exactly one assignment: MODEL = graph(...)")
    assignment = tree.body[0]
    if len(assignment.targets) != 1 or not isinstance(assignment.targets[0], ast.Name) or assignment.targets[0].id != "MODEL":
        raise ValueError("the only assignment target must be MODEL")
    allowed = (ast.Module, ast.Assign, ast.Name, ast.Store, ast.Load, ast.Call,
               ast.keyword, ast.List, ast.Constant, ast.UnaryOp, ast.USub)
    for item in ast.walk(tree):
        if not isinstance(item, allowed):
            raise ValueError("candidate syntax is not allowed: " + type(item).__name__)
        if isinstance(item, ast.Name) and item.id not in {"MODEL", "graph", "node"}:
            raise ValueError("unknown candidate capability: " + item.id)
        if isinstance(item, ast.Call):
            if not isinstance(item.func, ast.Name) or item.func.id not in {"graph", "node"}:
                raise ValueError("only graph(...) and node(...) calls are allowed")
            if item.args or any(keyword.arg is None for keyword in item.keywords):
                raise ValueError("constructor calls require named arguments")
    namespace = {}
    compiled = compile(tree, "candidate.py", "exec", dont_inherit=True, optimize=2)
    exec(compiled, {"__builtins__": {}, "graph": _graph, "node": _node}, namespace)
    return validate(namespace.get("MODEL"))


def _index_path(root: Path) -> Path:
    return root / "code-workspace" / "index.json"


def _index(root: Path) -> dict:
    path = _index_path(root)
    return lab.read_json(path) if path.exists() else {"schema": SCHEMA, "revisions": []}


def _literature_receipts() -> dict[str, dict]:
    path = os.getenv("AMY_ML_LITERATURE_RECEIPTS")
    if not path or not Path(path).exists():
        return {}
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    if len({row.get("id") for row in rows}) != len(rows):
        raise ValueError("duplicate literature receipt id")
    return {row["id"]: row for row in rows}


def _code_events(root: Path) -> list[dict]:
    path = root / "code-events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def _record_code_event(root: Path, operation: str, request: dict, outcome: str, error: str | None = None) -> dict:
    """Append a hash-chained code attempt and link a later success to the latest failure."""
    with _code_lock(root):
        events = _code_events(root)
        previous = events[-1]["event_sha256"] if events else None
        recovery_of = None
        if outcome == "success":
            recovered = {event.get("recovery_of") for event in events if event.get("recovery_of")}
            failure = next((event for event in reversed(events)
                            if event["operation"] == operation and event["outcome"] == "failure"
                            and event["id"] not in recovered), None)
            recovery_of = failure["id"] if failure else None
        event = {"schema": "amy.ml_code_event.v1", "id": f"code-event-{len(events)+1:04d}",
                 "operation": operation, "outcome": outcome,
                 "request_sha256": _sha(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()),
                 "error": error, "recovery_of": recovery_of, "previous_event_sha256": previous}
        event["event_sha256"] = _sha(json.dumps(event, sort_keys=True, separators=(",", ":")).encode())
        with (root / "code-events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return event


def _recovery_summary(root: Path) -> dict:
    events = _code_events(root)
    failures = [event for event in events if event["outcome"] == "failure"]
    recovered = {event["recovery_of"] for event in events if event.get("recovery_of")}
    return {"attempts": len(events), "failures": len(failures), "recovered_failures": len(recovered),
            "unresolved_failures": len([event for event in failures if event["id"] not in recovered])}


def _write_revision(root: Path, request: dict) -> dict:
    # Querying the trusted state first prevents code writes after selection lock.
    status = lab.execute({"operation": "status"}, root)
    if status.get("phase") != "search":
        raise ValueError("candidate workspace is sealed outside the search phase")
    architecture = compile_candidate(request["source"])
    lab.enforce_candidate_constraints(architecture)
    rationale = request["rationale"]
    parents = request["parents"]
    cited = request.get("literature_receipts", [])
    if not isinstance(rationale, str) or not 1 <= len(rationale) <= 2000:
        raise ValueError("rationale requires 1..2000 characters")
    if not isinstance(parents, list) or len(parents) > 2 or any(type(p) is not str for p in parents):
        raise ValueError("parents must contain zero, one or two measured screening ids")
    if not isinstance(cited, list) or len(cited) > 4 or len(set(cited)) != len(cited) or any(type(value) is not str for value in cited):
        raise ValueError("literature_receipts must contain zero to four distinct receipt ids")
    receipts = _literature_receipts()
    literature_arm = CODE_ARM in {"open_literature", "experimental"}
    if CODE_PROTOCOL in {"pilot-v2", "pilot-v3"} and literature_arm and not cited:
        raise ValueError("the literature arm requires at least one actual literature receipt per revision")
    if not literature_arm and cited:
        raise ValueError("literature receipts are forbidden in a no-literature arm")
    if any(identifier not in receipts for identifier in cited):
        raise ValueError("unknown literature receipt id")
    lowered = rationale.lower()
    if "random control" in lowered or "control arm" in lowered:
        raise ValueError("adaptive candidate rationale cannot claim tool-generated random-control status")
    with _code_lock(root):
        index = _index(root)
        duplicate = next((row for row in index["revisions"]
                          if row["architecture"] == architecture), None)
        if duplicate is not None:
            return {"schema": SCHEMA, "status": "semantic_duplicate",
                    "existing_revision": duplicate,
                    "submitted_source_sha256": _sha(request["source"].encode("utf-8")),
                    "message": "No new revision was written: this program compiles to an existing architecture."}
        number = len(index["revisions"]) + 1
        identifier = f"revision-{number:03d}"
        folder = root / "code-workspace" / identifier
        folder.mkdir(parents=True, exist_ok=False)
        raw = request["source"].encode("utf-8")
        (folder / "candidate.py").write_bytes(raw)
        row = {"id": identifier, "source_sha256": _sha(raw),
               "architecture": architecture, "parents": parents,
               "rationale": rationale, "literature_receipts": cited,
               "literature_receipt_sha256": {identifier: _sha(json.dumps(receipts[identifier], sort_keys=True,
                                                    separators=(",", ":")).encode()) for identifier in cited},
               "evaluated_trial_id": None}
        lab.write_json(folder / "manifest.json", row)
        index["revisions"].append(row)
        lab.write_json(_index_path(root), index)
    return {"schema": SCHEMA, "status": "written", "revision": row,
            "workspace_path": str(folder.relative_to(root)),
            "message": "Edit by writing a new full revision; prior source remains immutable."}


def _evaluate_revision(root: Path, identifier: str) -> dict:
    with _code_lock(root):
        index = _index(root)
        matches = [row for row in index["revisions"] if row["id"] == identifier]
        if not matches:
            raise ValueError("unknown code revision")
        row = matches[0]
        source = root / "code-workspace" / identifier / "candidate.py"
        if _sha(source.read_bytes()) != row["source_sha256"]:
            raise ValueError("candidate source hash mismatch")
        if row["evaluated_trial_id"]:
            return {"schema": SCHEMA, "cached": True, "revision": row,
                    "trial": lab.execute({"operation": "inspect", "id": row["evaluated_trial_id"]}, root)}
    result = lab.execute({"operation": "evaluate", "architecture": row["architecture"],
                          "rationale": row["rationale"], "parents": row["parents"]}, root)
    trial = result.get("trial") if isinstance(result, dict) else None
    if isinstance(trial, dict) and trial.get("id"):
        with _code_lock(root):
            index = _index(root)
            current = next(item for item in index["revisions"] if item["id"] == identifier)
            current["evaluated_trial_id"] = trial["id"]
            binding = {"revision": identifier, "source_sha256": current["source_sha256"],
                       "trial_id": trial["id"], "architecture": current["architecture"]}
            lab.write_json(root / "code-workspace" / identifier / "evaluation-binding.json", binding)
            lab.write_json(_index_path(root), index)
            row = current
    return {"schema": SCHEMA, "revision": row, "laboratory_result": result}


def _execute(request, root):
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    root = Path(root)
    operation = request.get("operation")
    write_keys = {"operation", "source", "parents", "rationale", "literature_receipts"} if CODE_PROTOCOL in {"pilot-v2", "pilot-v3"} else {"operation", "source", "parents", "rationale"}
    expected = {"status": {"operation"}, "baseline": {"operation"},
                "write": write_keys,
                "evaluate": {"operation", "revision"},
                "promote": {"operation", "id", "rationale"},
                "inspect": {"operation", "id"}, "finalize": {"operation"},
                "advance": {"operation"}}
    if operation not in expected or set(request) != expected[operation]:
        raise ValueError("invalid operation or exact keys: " + str(expected.get(operation)))
    if operation == "write":
        return _write_revision(root, request)
    if operation == "evaluate":
        return _evaluate_revision(root, request["revision"])
    if operation == "inspect" and request["id"].startswith("revision-"):
        row = next((item for item in _index(root)["revisions"] if item["id"] == request["id"]), None)
        if row is None:
            raise ValueError("unknown code revision")
        return {"schema": SCHEMA, "revision": row,
                "source": (root / "code-workspace" / request["id"] / "candidate.py").read_text()}
    result = lab.execute(request, root)
    if operation == "status" and isinstance(result, dict):
        result = {**result, "laboratory_schema": result.get("schema"), "schema": SCHEMA,
            "operations": "status; baseline; write(source,parents,rationale,literature_receipts); evaluate(revision); inspect(id); promote(id,rationale); finalize; advance" if CODE_PROTOCOL in {"pilot-v2", "pilot-v3"} else "status; baseline; write(source,parents,rationale); evaluate(revision); inspect(id); promote(id,rationale); finalize; advance",
            "code_workspace": {
            "schema": SCHEMA, "revisions": _index(root)["revisions"],
            "language": "capability-free Python: MODEL = graph(... nodes=[node(...)])",
            "writable_scope": "code-workspace only; evaluator, data and test are outside candidate capabilities"},
            "recovery_metrics": _recovery_summary(root)}
    return result


def execute(request, root):
    operation = request.get("operation") if isinstance(request, dict) else None
    if operation not in {"write", "evaluate"}:
        return _execute(request, root)
    try:
        result = _execute(request, root)
    except Exception as exc:
        _record_code_event(Path(root), operation, request, "failure", type(exc).__name__ + ": " + str(exc))
        raise
    event = _record_code_event(Path(root), operation, request, "success")
    if isinstance(result, dict):
        result = {**result, "code_event": event, "recovery_metrics": _recovery_summary(Path(root))}
    return result


def ml_code_architecture_lab(query):
    try:
        if not isinstance(query, str) or len(query.encode()) > 32768:
            raise ValueError("query must be a JSON string <=32768 bytes")
        root = os.getenv("AMY_ML_LAB_ROOT")
        if not root:
            raise ValueError("operator must configure AMY_ML_LAB_ROOT")
        result = execute(json.loads(query), root)
        if (Path(root) / "seal.json").exists():
            result = {**result, "artifact_seal_sha256": lab.digest(Path(root) / "seal.json")}
        return json.dumps(result, allow_nan=False)
    except Exception as exc:
        return json.dumps({"schema": SCHEMA, "status": "error", "success": False,
                           "error": type(exc).__name__ + ": " + str(exc)})


TOOL_DESCRIPTOR = {"name": "ml_code_architecture_lab", "domain": "mathematics",
 "function": ml_code_architecture_lab,
 "description": "Persistent neural architecture code evolution. AMY writes immutable candidate.py revisions in a capability-free Python subset, then evaluates and promotes them through a sealed trainer with held-out test and random control.",
 "input_format": "JSON string: status/baseline/finalize/advance; write(source,parents,rationale); evaluate(revision); inspect(id); promote(id,rationale)",
 "output_format": "Code hashes, measured scores, lineage, closure criteria and sealed comparison",
 "evidence_grade": "real_local"}
