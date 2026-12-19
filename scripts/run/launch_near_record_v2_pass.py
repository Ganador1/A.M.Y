#!/usr/bin/env python3
"""run-04: 10 full-A.M.Y agents on the four near-record problems, with the run-03 audit fixes.

Changes against the run-03 launcher (not distributed), all from the 2026-12-17 audit:
- no prescribed methods: each cell gets the problem, the verified state of the art and a broad
  emphasis (constructions / local search / exact solving) only. Run-03's prescribed families were
  partly refuted already and the cells that found SOTA-matching witnesses did so with their own ideas;
- seeds: every valid witness of runs 1-3 is re-verified and the best goes on the shared board
  (incl. run-03's unregistered R(5,5)>=43 and R(3,3,3,3)>=51 witnesses); ALL dead ends of runs 1-3
  (boards and workspace frontier_dead_end files) go on the board and into the workspace;
- submission: the host now also harvests frontier_candidate*.json / frontier_dead_end*.json from the
  workspace root after every action and publishes valid frontier_verify candidates;
- solver facts in the manual (CaDiCaL/Kissat ignore interrupt in this pysat; core.sandbox_sat.solve
  enforces a real limit; sat_solve now kills at time_limit); timed-out sandbox runs keep partial output;
  up to 2 background jobs per workspace;
- auditability: source-tree manifest at launch and at the end, and every cell's evidence seal root
  appended to campaign_manifest.jsonl.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.frontier_board import FrontierBoard  # noqa: E402
from core.sota_seeds.open_math_frontier import OPEN_MATH_SOTA_BASELINES, verify_open_math_candidate  # noqa: E402

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
MODEL_NAME = "deepseek-v4.1-flash:1214"
SCHEMA = "amy.near_record_v2_pass.v1"
CAMPAIGN_BASE = ROOT / "output" / "amy-math10-frontier-20261217"
PREVIOUS_RUNS = ["run-01", "run-02", "run-03-near-record"]

ACTIONS = ["research", "search_literature", "experiment", "run_scientific_tool", "decompose_goal",
           "create_skill", "write_paper", "think_more", "finish_session"]
TOOLS = ["sat_solve", "cpsat_solve", "milp_solve", "graph_analyze", "smt_solve", "frontier_verify",
         "solver_job_start", "solver_job_status", "solver_job_cancel", "julia_computation",
         "lean4_prove_certificate", "sympy_solve_equation", "sympy_simplify", "sympy_prime_analysis",
         "number_theory_advanced", "sequence_analyzer", "symbolic_calculus", "z3_prover", "z3_verify_theorem",
         "graph_theory"]

GROUPS: dict[str, dict] = {
    "vdw27": {
        "baseline_key": "W(2,7)", "candidate_type": "vdw_w27_coloring",
        "old_cells": ["open-09-vdw27", "vdw27-"],
        "title": "Van der Waerden number W(2,7): a 2-colouring of {1,...,3704}",
        "statement": ("Find a 2-colouring of {1,...,N} with N >= 3704 and no monochromatic 7-term arithmetic "
                      "progression; it proves W(2,7) >= N+1 >= 3705."),
        "schema": '{"candidate_type": "vdw_w27_coloring", "colors": [colour of 1, ..., colour of N] (0/1)}',
    },
    "r310": {
        "baseline_key": "R(3,10)", "candidate_type": "ramsey_r3_10_graph",
        "old_cells": ["open-03-r3-10", "r310-"],
        "title": "Ramsey number R(3,10): a 40-vertex graph",
        "statement": ("Find a triangle-free graph on 40 vertices with independence number at most 9; with the known "
                      "upper bound it proves R(3,10) = 41."),
        "schema": '{"candidate_type": "ramsey_r3_10_graph", "n": 40, "edges": [[u, v], ...]} (or "adjacency")',
    },
    "r55": {
        "baseline_key": "R(5,5)", "candidate_type": "ramsey_r55_graph",
        "old_cells": ["open-04-r55", "r55-"],
        "title": "Ramsey number R(5,5): a 43-vertex graph",
        "statement": ("Find a graph on 43 vertices with no K_5 and no independent set of size 5; it proves R(5,5) >= 44."),
        "schema": '{"candidate_type": "ramsey_r55_graph", "n": 43, "edges": [[u, v], ...]} (or "adjacency")',
    },
    "r3333": {
        "baseline_key": "R(3,3,3,3)", "candidate_type": "ramsey_r3333_coloring",
        "old_cells": ["open-05-r3333", "r3333-"],
        "title": "Multicolour Ramsey R(3,3,3,3): a 4-colouring of K_51",
        "statement": ("Find a 4-colouring of the edges of K_51 with no monochromatic triangle; it proves R(3,3,3,3) >= 52."),
        "schema": '{"candidate_type": "ramsey_r3333_coloring", "coloring": n x n symmetric matrix of colours 0..3}',
    },
}

EMPHASES = {
    "constructions": "algebraic and symmetric constructions (you choose the groups, symmetries and lifts)",
    "local": "local search and metaheuristics on full-size instances (you design moves, objectives and restarts)",
    "exact": "exact solving (SAT / CP-SAT / ILP) with your own encodings, symmetry handling and decompositions",
}
CELLS = [
    ("vdw27-a-constructions", "vdw27", "constructions", 0.50),
    ("vdw27-b-local", "vdw27", "local", 0.45),
    ("vdw27-c-exact", "vdw27", "exact", 0.40),
    ("r310-a-constructions", "r310", "constructions", 0.50),
    ("r310-b-local", "r310", "local", 0.45),
    ("r310-c-exact", "r310", "exact", 0.40),
    ("r55-a-local", "r55", "local", 0.45),
    ("r55-b-exact", "r55", "exact", 0.40),
    ("r3333-a-constructions", "r3333", "constructions", 0.50),
    ("r3333-b-local", "r3333", "local", 0.45),
]

TOOL_MANUAL = """## TOOL MANUAL (checked on 2026-12-17)
W. WORKSPACE: {workspace} (persistent across cycles; sandbox experiments, tools and background jobs all read/write it).
   {seed_note}
S. SHARED FRONTIER BOARD ({board_path}) and witness directory ({witness_dir}) are shared with your teammates on the
   same problem. New verified witnesses from any teammate appear there: re-read them before starting a new line of work.
   Full list of strategy families already refuted in runs 1-3: {dead_ends_file} . Read it before choosing a method.
A. `experiment`: Python {pyver} sandbox, own temporary working directory, {sbx_time} s wall, 1 CPU, {sbx_mem} MB RSS, no
   network, no subprocess/importlib/exec(/eval(/ctypes, no os.environ reads. Installed: ortools 9.15 (CP-SAT,
   num_workers=1), python-sat, z3, networkx 3.6, numpy 2.5, scipy 1.18 (HiGHS), highspy, sympy, mpmath.
   Keep stdout under 4,000 bytes. If a run reaches the time limit it is killed; what it already printed and the files in
   its working directory are kept, but stop and save your best state before the limit anyway.
   SAT TIME LIMITS: in this python-sat, cadical153/cadical195/kissat404/lingeling IGNORE interrupt(), so
   threading.Timer + solve_limited never stops them. Use `from core.sandbox_sat import solve;
   status, model = solve(clauses, solver="cadical195", time_limit=120)` (any solver, hard limit, status SAT/UNSAT/UNKNOWN),
   or glucose4/glucose42/minisat22 (these honour interrupt), or the sat_solve tool.
B. SUBMITTING A WITNESS (schema: {schema}). Any of these reaches the host verifier, which re-checks it from scratch:
   (1) write frontier_candidate.json in the experiment's own working directory (relative path);
   (2) print one line `FRONTIER_CANDIDATE_JSON: {{...}}` in an experiment;
   (3) write a file named frontier_candidate*.json directly in the workspace root (harvested after every action);
   (4) call frontier_verify with the candidate: a valid candidate is published too.
   The verdict (valid/value/sota_status or the violated constraint) is shown to you in the next cycle's outcome under
   `frontier_verification`. Record refuted or exhausted families as frontier_dead_end.json ({{"family": ..., "reason": ...}})
   in the working directory or the workspace root.
C. `run_scientific_tool` (domain "mathematics"; tool_input may be a JSON object or a JSON string):
   - sat_solve {{"clauses" | "cnf_path" | "dimacs", "cardinality": [...], "solver", "time_limit" <= 240, "max_models"}}:
     the solver now runs in a child process killed at time_limit (works for every solver); SAT models are re-checked.
   - cpsat_solve, milp_solve, graph_analyze (exact clique / independence numbers with witnesses, <= 600 vertices),
     smt_solve (SMT-LIB2), frontier_verify (exact host verdict; valid candidates are published).
   - solver_job_start {{"workspace": "{workspace}", "code": "<python>" | "script_path": "<workspace>/name.py",
     "wall_seconds" <= 14400, "name"}}: background search that keeps running while you think (1 CPU, <= 1536 MB, same
     safety policy as experiments). Up to 2 jobs at once per workspace. With script_path the file keeps its name.
     Its cwd is <workspace>/jobs/<job_id>; write checkpoints there; poll with solver_job_status, stop with solver_job_cancel.
     A job does not submit: write its result as frontier_candidate*.json in the workspace root or verify it with frontier_verify.
   - julia_computation: Julia 1.x code (about 1 s start-up). Use Julia syntax (double quotes for strings).
   - lean4_prove_certificate (core Lean; narrow Mathlib imports cost ~40 s; never `import Mathlib`), z3_prover,
     z3_verify_theorem, graph_theory, sympy_* , number_theory_advanced, sequence_analyzer, symbolic_calculus.
E. Literature: `research` (arXiv + Semantic Scholar, keywords) and `search_literature` (OpenAlex, Crossref, ...).
   A strict advance over the published bound is a CANDIDATE until a human priority check.
"""

CONTRACT = """A.M.Y NEAR-RECORD CAMPAIGN v2 ({cell} | team {group} | emphasis: {emphasis_name})
1. GOAL: {statement} The current shared best is on the Frontier Board; the published bound is {bound}.
2. METHOD IS YOURS. Your team-mates cover other emphases; yours is {emphasis}. This is a direction, not a recipe:
   choose concrete methods yourself, measure them, and switch when the data says so. Do not repeat refuted families
   (see the dead-ends file); if you deliberately revisit one, say what is different.
3. HONESTY: ground every claim in experiment / tool IDs and host verdicts. A file you wrote is not a result until the
   host verdict says valid. Never name a file 'witness' or 'found' before that.
4. BUDGET: {max_cycles} cycles and about {wall_hours} h of wall clock. Prefer background jobs for anything longer than a
   few minutes. Call finish_session around cycle {finish_hint} with real IDs, the best verified value, dead ends and next steps.
5. PUBLICATION: write_paper only after a host-verified strict advance (NEW_SOTA_ADVANCE).
{tool_manual}"""


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _old_cell_dirs(ginfo: dict) -> list[Path]:
    out = []
    for run in PREVIOUS_RUNS:
        rd = CAMPAIGN_BASE / run
        if not rd.is_dir():
            continue
        for d in sorted(rd.iterdir()):
            if d.is_dir() and any(d.name == p or (p.endswith("-") and d.name.startswith(p)) for p in ginfo["old_cells"]):
                out.append(d)
    return out


def _candidate_from_file(path: Path, ctype: str):
    try:
        if path.stat().st_size > 8_388_608:
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    for o in (obj if isinstance(obj, list) else [obj]):
        if not isinstance(o, dict):
            continue
        if o.get("candidate_type") == ctype and isinstance(o.get("witness"), dict):
            return {"candidate_type": ctype, **o["witness"]}
        if o.get("candidate_type") == ctype:
            return o
    return None


def _collect_seeds(gk: str, ginfo: dict) -> tuple[list[dict], list[dict]]:
    """Re-verify every witness-like file of runs 1-3 for this group; collect all dead ends."""
    ctype = ginfo["candidate_type"]
    files: list[Path] = []
    dead_end_items: list[dict] = []
    for d in _old_cell_dirs(ginfo):
        for sub in (d / "frontier" / "witnesses", d / "workspace", d):
            if sub.is_dir():
                files.extend(p for p in sub.iterdir() if p.is_file() and p.suffix == ".json")
        b = d / "frontier" / "frontier_board.json"
        if b.is_file():
            dead_end_items.extend(json.loads(b.read_text(encoding="utf-8")).get("dead_ends") or [])
        dead_files = []
        if (d / "workspace").is_dir():
            dead_files += [p for p in (d / "workspace").rglob("*.json")
                           if "jobs" not in p.relative_to(d / "workspace").parts[:1]
                           and any(k in p.name.lower() for k in ("dead_end", "deadend", "dead-end"))]
        dead_files += [p for p in d.glob("frontier_dead_end*.json")]
        for p in dead_files:
            try:
                if p.stat().st_size > 4_000_000:
                    continue
                obj = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            for o in (obj if isinstance(obj, list) else obj.get("dead_ends", [obj]) if isinstance(obj, dict) else []):
                if isinstance(o, dict) and o.get("family"):
                    dead_end_items.append({**o, "cell": o.get("cell") or d.name, "experiment_id": f"file:{p.name}"})
        # run-03 models overwrote frontier_dead_end.json; recover every family/reason pair from its evidence blobs
        if d.parent.name == "run-03-near-record":
            for blob in (d / "data" / "execution_evidence").glob("run_*/blobs/*.bin"):
                try:
                    if blob.stat().st_size > 3_000_000:
                        continue
                    text = blob.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for m in re.finditer(r'"family"\s*:\s*"([^"\\\n]{5,200})"\s*,\s*"reason"\s*:\s*"([^"\\\n]{5,600})"', text):
                    fam, reason = m.group(1), m.group(2)
                    if any(t in fam + reason for t in ("%s", "%d", "{", "}")):
                        continue  # code templates / f-string fragments, not real results
                    if re.search(r"inconclusive|non-conclusive|not exhausted|partial", reason, re.I):
                        continue  # not a refutation
                    dead_end_items.append({"family": fam, "reason": reason, "cell": d.name,
                                           "experiment_id": f"evidence_blob:{blob.name[:16]}", "from_blob": True})
    shared = CAMPAIGN_BASE / "run-03-near-record" / "shared_frontiers" / gk
    if (shared / "witnesses").is_dir():
        files.extend(p for p in (shared / "witnesses").iterdir() if p.suffix == ".json")
    if (shared / "frontier_board.json").is_file():
        dead_end_items.extend(json.loads((shared / "frontier_board.json").read_text(encoding="utf-8")).get("dead_ends") or [])
    valid: dict[str, dict] = {}
    for p in files:
        cand = _candidate_from_file(p, ctype)
        if cand is None:
            continue
        v = verify_open_math_candidate(cand)
        if v.get("valid") and v["sha256"] not in valid:
            valid[v["sha256"]] = {"verdict": v, "source": str(p)}
    seen, dead_ends = set(), []
    # boards and files first, evidence-blob recoveries only for families not already known
    for de in sorted(dead_end_items, key=lambda x: bool(x.get("from_blob"))):
        fam, reason = str(de.get("family", "")).strip(), str(de.get("reason", "")).strip()
        key = fam.lower()
        if fam and reason and key not in seen:
            seen.add(key)
            dead_ends.append({"family": fam, "reason": reason, "cell": str(de.get("cell", "")),
                              "experiment_id": str(de.get("experiment_id", ""))})
    ranked = sorted(valid.values(), key=lambda x: -float(x["verdict"]["value"]))
    return ranked, dead_ends


def _seed_group(gk: str, ginfo: dict, shared_root: Path) -> dict:
    gdir = shared_root / gk
    wdir = gdir / "witnesses"
    wdir.mkdir(parents=True, exist_ok=True)
    bkey = ginfo["baseline_key"]
    board = FrontierBoard(gdir / "frontier_board.json", sota_baselines={bkey: OPEN_MATH_SOTA_BASELINES[bkey]})
    ranked, dead_ends = _collect_seeds(gk, ginfo)
    kept_values, kept = set(), []
    floor = OPEN_MATH_SOTA_BASELINES[bkey]["lower"] - 1
    for item in ranked:  # best witness per distinct value, only values within 1 of the published bound
        v = item["verdict"]
        if v["value"] in kept_values or len(kept_values) >= 2 or (kept_values and v["value"] < floor):
            continue
        kept_values.add(v["value"])
        safe = "".join(ch if ch.isalnum() else "_" for ch in str(v["target"]))
        wp = wdir / f"{safe}__v{v['value']}__{v['sha256'][:12]}.json"
        wp.write_text(json.dumps({"candidate_type": v["candidate_type"], "target": v["target"], "kind": v["kind"],
                                  "value": v["value"], "statement": v.get("statement"), "sha256": v["sha256"],
                                  "cell": "seed", "experiment_id": f"seed:{item['source']}",
                                  "verifier": "host_open_math_verifier (re-verified at launch)",
                                  "witness": v.get("witness")}) + "\n", encoding="utf-8")
        board.record_verified_result(target=v["target"], value=v["value"], kind=v["kind"], cell="seed",
                                     experiment_id=f"seed:{Path(item['source']).name}",
                                     verifier="host_open_math_verifier (re-verified at launch)",
                                     verified_independently=True, witness_sha256=v["sha256"],
                                     notes=f"witness={wp}; source={item['source']}")
        kept.append({"value": v["value"], "path": str(wp), "source": item["source"]})
    for de in dead_ends:
        board.record_dead_end(family=de["family"], reason=de["reason"], cell=de["cell"] or "previous_run",
                              experiment_id=de["experiment_id"])
    dfile = gdir / "all_previous_dead_ends.json"
    dfile.write_text(json.dumps(dead_ends, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"board_path": str(gdir / "frontier_board.json"), "witness_dir": str(wdir), "seeds": kept,
            "dead_ends": len(dead_ends), "dead_ends_file": str(dfile)}


def _seed_cell(cell_dir: Path, slug: str, subgoals: list[str]) -> None:
    mission = cell_dir / "data" / "missions" / slug
    mission.mkdir(parents=True, exist_ok=True)
    for sub in ("data/experiments", "data/execution_evidence", "data/skill_library", "logs", "reports", "papers",
                "sandbox/scripts", "workspace"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)
    now = time.time()
    goals = [{"id": uuid.uuid4().hex[:8], "description": t, "parent_id": None, "status": "active",
              "priority": round(max(0.55, 0.95 - 0.05 * i), 2), "created_at": now, "completed_at": None,
              "retired_at": None, "retirement_reason": "", "depth": 1, "result": "", "attempts": 0, "max_attempts": 10}
             for i, t in enumerate(subgoals)]
    (mission / "goal_stack.json").write_text(json.dumps({"mission_id": None, "mission_goal": "", "subgoals": goals},
                                                        indent=2, ensure_ascii=False), encoding="utf-8")


SOURCE_DIRS = ["core", "cognition", "memory", "senses", "skills", "sandbox", "communication", "evolution", "atlas/app"]


def source_manifest() -> dict:
    files = {}
    for d in SOURCE_DIRS:
        base = ROOT / d
        if base.is_dir():
            for p in sorted(base.rglob("*.py")):
                if "__pycache__" not in p.parts:
                    files[str(p.relative_to(ROOT))] = _sha(p.read_bytes())
    for f in ("amy.py", "config.yaml", "scripts/run/launch_near_record_v2_pass.py"):
        if (ROOT / f).is_file():
            files[f] = _sha((ROOT / f).read_bytes())
    tree = _sha(json.dumps(files, sort_keys=True).encode())
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"tree_sha256": tree, "files": len(files), "git_head": git, "per_file": files}


def prepare_campaign(campaign_dir: Path, *, max_cycles: int, sbx_time: int, sbx_mem: int, llm_timeout: int,
                     wall_timeout: int, cells_filter: list[str] | None) -> dict:
    campaign_dir = campaign_dir.resolve()
    for req in (VENV_PYTHON, AMY_ENTRY, ROOT / "core" / "frontier_board.py", ROOT / "core" / "sandbox_sat.py"):
        if not req.exists():
            raise FileNotFoundError(f"required runtime file missing: {req}")
    campaign_dir.mkdir(parents=True, exist_ok=False)
    src = source_manifest()
    (campaign_dir / "source_manifest_at_launch.json").write_text(json.dumps(src, indent=1) + "\n", encoding="utf-8")
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    pyver = subprocess.run([str(VENV_PYTHON), "-c", "import sys;print(sys.version.split()[0])"],
                           capture_output=True, text=True, check=True).stdout.strip()
    shared_root = campaign_dir / "shared_frontiers"
    groups = {gk: _seed_group(gk, g, shared_root) for gk, g in GROUPS.items()}
    selected = [c for c in CELLS if not cells_filter or c[0] in cells_filter]
    if not selected:
        raise ValueError("no cells selected")
    manifest = []
    for cell, gk, emph, temp in selected:
        g, sg = GROUPS[gk], groups[gk]
        base = OPEN_MATH_SOTA_BASELINES[g["baseline_key"]]
        bound = f"{g['baseline_key']} >= {base['lower']}" + (f" (upper bound {base['upper']})" if "upper" in base else "")
        cell_dir = campaign_dir / cell
        cell_dir.mkdir()
        subgoals = [
            f"Read the shared board, the seeded witnesses in {sg['witness_dir']} and the dead-ends file {sg['dead_ends_file']}.",
            "Validate your own exact checker against frontier_verify on a seeded witness.",
            f"Pursue your emphasis ({EMPHASES[emph]}) with methods you choose; measure, keep the best state, record refuted families.",
            f"Submit any witness that beats the shared board for {g['baseline_key']} and report the best verified value at the end.",
        ]
        _seed_cell(cell_dir, f"{gk}-{emph}", subgoals)
        workspace = cell_dir / "workspace"
        best = ", ".join(f"{g['baseline_key']} >= {s['value']}" for s in sg["seeds"]) or "none"
        seed_note = (f"Verified witnesses from runs 1-3 (re-checked at launch): {best}; files in {sg['witness_dir']}. "
                     f"{sg['dead_ends']} refuted families from runs 1-3 are listed in {sg['dead_ends_file']}.")
        manual = TOOL_MANUAL.format(workspace=workspace, seed_note=seed_note, board_path=sg["board_path"],
                                    witness_dir=sg["witness_dir"], dead_ends_file=sg["dead_ends_file"], pyver=pyver,
                                    sbx_time=sbx_time, sbx_mem=sbx_mem, schema=g["schema"])
        contract = CONTRACT.format(cell=cell, group=gk, emphasis_name=emph, emphasis=EMPHASES[emph],
                                   statement=g["statement"], bound=bound, max_cycles=max_cycles,
                                   wall_hours=round(wall_timeout / 3600, 1), finish_hint=max(1, max_cycles - 3),
                                   tool_manual=manual)
        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {"goal": f"{g['statement']} Published bound: {bound} ({base['source']}). Schema: {g['schema']}.",
                          "description": f"{g['title']} ({emph})", "urgency": "high"}
        cfg["llm"].update({"provider": "ollama_cloud", "base_url": "https://ollama.com/api", "max_concurrency": 1,
                           "total_timeout": llm_timeout, "read_timeout": llm_timeout,
                           "tool_observation_mode": "certified_summary", "experiment_receipt_context": True,
                           "stream_transport": True, "first_byte_timeout": 300, "idle_timeout": 180,
                           "max_attempts": 4, "retry_backoff_seconds": 5})
        cfg["llm"]["reasoner"] = {"model": MODEL_NAME, "temperature": temp, "max_tokens": 131072,
                                  "recovery_max_tokens": 32768, "code_gen_max_tokens": 32768, "num_ctx": 1048576, "think": "max"}
        cfg["llm"]["fast"] = {"model": MODEL_NAME, "temperature": 0.35, "max_tokens": 32768, "num_ctx": 1048576, "think": "max"}
        cfg["llm"]["reflection"] = {"max_tokens": 65536, "think": "max"}
        cfg["atlas"] = {"model": MODEL_NAME, "peer_review_timeout_seconds": 600}
        cfg["heartbeat"] = {
            "cell_id": cell, "inject_scientific_tool_schemas": True, "allowed_scientific_tools": TOOLS,
            "allowed_actions": ACTIONS, "operating_contract": contract,
            "frontier_board_path": sg["board_path"],
            "sota_baselines": {g["baseline_key"]: OPEN_MATH_SOTA_BASELINES[g["baseline_key"]]},
            "workspace_dir": str(workspace),
            "stagnation_pivot_cycles": 4, "max_cycles": max_cycles, "base_interval_seconds": 1,
            "focused_interval_seconds": 1, "idle_interval_seconds": 2, "max_cycles_before_reflection": 5,
            "memory_checkpoint_interval": 5, "continuous_mission": False, "require_tool_certificate": False,
            "require_session_synthesis_validation": False, "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24, "experiment_receipt_projection": "legacy",
        }
        cfg["evidence"] = {"enabled": True, "root": "./data/execution_evidence", "provenance_per_run": False,
                           "additional_sources": [str(ROOT / p) for p in (
                               "core/sota_seeds/open_math_frontier.py", "core/frontier_board.py", "core/sandbox_sat.py",
                               "atlas/app/math_solver_runner.py", "atlas/app/math_solver_tools.py",
                               "scripts/run/launch_near_record_v2_pass.py")]}
        cfg["memory"].update({"namespace_by_mission": True, "mission_namespace": f"{gk}-{emph}",
                              "mission_memory_root": "./data/missions", "vector_db_path": "./data/chromadb",
                              "knowledge_graph_path": "./data/knowledge_graph.json",
                              "episodic_log_path": "./data/episodic_memory.jsonl",
                              "max_episodic_before_consolidation": 1000, "belief_confidence_threshold": 0.3})
        cfg["skills"] = {"library_path": "./data/skill_library", "max_retrieval": 5, "use_embedding_recall": False}
        cfg["research"] = {"max_papers_per_search": 8, "sources": ["arxiv", "semantic_scholar"], "download_pdfs": False}
        cfg["curiosity"] = {"epistemic_weight": 0.85, "surprise_threshold": 0.45, "novelty_decay": 0.95}
        cfg["communication"] = {"method": "file", "breakthrough_threshold": 0.55, "report_path": "./reports/",
                                "max_reports_per_day": 10}
        cfg["sandbox"] = {"enabled": True, "use_docker": False, "require_isolation": False, "allow_network": False,
                          "allow_subprocess": False, "max_execution_time": sbx_time, "max_cpu_workers": 1,
                          "max_memory_mb": sbx_mem, "allowed_languages": ["python"]}
        cfg["logging"] = {"level": "INFO", "thought_log_path": "./logs/stream_of_consciousness.jsonl",
                          "action_log_path": "./logs/actions.jsonl"}
        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        (cell_dir / "config.yaml").write_bytes(cfg_bytes)
        manifest.append({"cell": cell, "group": gk, "emphasis": emph, "cell_dir": str(cell_dir),
                         "config_path": str(cell_dir / "config.yaml"), "config_sha256": _sha(cfg_bytes),
                         "workspace": str(workspace), "board_path": sg["board_path"]})
    plan = {"schema": SCHEMA, "created_utc": datetime.now(timezone.utc).isoformat(), "model": MODEL_NAME, "think": "max",
            "max_cycles": max_cycles, "sandbox_time_seconds": sbx_time, "sandbox_memory_mb": sbx_mem,
            "llm_timeout_seconds": llm_timeout, "wall_timeout_seconds": wall_timeout,
            "source_tree_sha256_at_launch": src["tree_sha256"], "git_head": src["git_head"],
            "groups": groups, "cells": manifest}
    (campaign_dir / "campaign_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return plan


def _seal_root(cell_dir: Path) -> dict:
    runs = sorted((cell_dir / "data" / "execution_evidence").glob("run_*"))
    if not runs:
        return {"sealed": False}
    seal = runs[-1] / "seal.json"
    if not seal.is_file():
        return {"sealed": False, "run": runs[-1].name}
    data = json.loads(seal.read_text(encoding="utf-8"))
    return {"sealed": True, "run": runs[-1].name, "root_sha256": data.get("root_sha256") or data.get("merkle_root"),
            "seal_sha256": _sha(seal.read_bytes())}


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int, stagger_s: int) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    run_path = campaign_dir / "campaign_run.json"
    manifest_path = campaign_dir / "campaign_manifest.jsonl"
    if run_path.exists():
        raise FileExistsError("campaign already started")
    env = dict(os.environ)
    env.update({"PYTHONPATH": str(ROOT), "AMY_MAX_CONCURRENT_LLM_CALLS": "1", "PYTHONUNBUFFERED": "1",
                "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                "VECLIB_MAXIMUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
                "AMY_USE_LLM_ENHANCER": "1", "AMY_USE_LLM_JUDGE": "1", "AMY_USE_EVOLUTION": "1",
                "AMY_USE_LLM_METAREVIEW": "1", "AMY_PUBLICATION_LITERATURE_AUDIT": "1",
                "AMY_ENHANCER_MODEL": MODEL_NAME, "AMY_RANKING_MODEL": MODEL_NAME, "AMY_EVOLUTION_MODEL": MODEL_NAME})
    state = {"schema": SCHEMA + ".run", "started_utc": datetime.now(timezone.utc).isoformat(),
             "wall_timeout_seconds": wall_timeout_s, "grace_seconds": grace_s, "stagger_seconds": stagger_s,
             "status": "running", "timeout_triggered": False, "cells": {}}

    def save() -> None:
        tmp = run_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, run_path)

    def append_manifest(entry: dict) -> None:
        with manifest_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")

    append_manifest({"event": "launch", "utc": state["started_utc"], "source_tree_sha256": plan["source_tree_sha256_at_launch"],
                     "plan_sha256": _sha((campaign_dir / "campaign_plan.json").read_bytes())})
    children = []
    for i, info in enumerate(plan["cells"]):
        if i and stagger_s:
            await asyncio.sleep(stagger_s)
        cell_dir = Path(info["cell_dir"])
        with (cell_dir / "amy_stdout.log").open("wb") as log_file:
            proc = await asyncio.create_subprocess_exec(str(VENV_PYTHON), "-B", str(AMY_ENTRY), "--config",
                                                        info["config_path"], cwd=str(cell_dir), env=env,
                                                        stdout=log_file, stderr=subprocess.STDOUT)
        children.append((info["cell"], cell_dir, proc))
        state["cells"][info["cell"]] = {"pid": proc.pid, "exit_code": None, "stopped_by": None,
                                        "started_utc": datetime.now(timezone.utc).isoformat(), "finished_utc": None}
        save()

    async def wait_one(cell: str, cell_dir: Path, proc) -> None:
        rc = await proc.wait()
        rec = state["cells"][cell]
        rec.update({"exit_code": rc, "stopped_by": rec["stopped_by"] or "self",
                    "finished_utc": datetime.now(timezone.utc).isoformat()})
        save()
        append_manifest({"event": "cell_exit", "cell": cell, "utc": rec["finished_utc"], "exit_code": rc,
                         "stopped_by": rec["stopped_by"], **_seal_root(cell_dir)})
        print(f"[{datetime.now(timezone.utc):%H:%M:%SZ}] {cell} exited rc={rc} stopped_by={rec['stopped_by']}", flush=True)

    waiters = [asyncio.create_task(wait_one(c, d, p)) for c, d, p in children]
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass
    stop_task = asyncio.create_task(stop_event.wait())
    all_done = asyncio.gather(*waiters)
    await asyncio.wait([all_done, stop_task], timeout=wall_timeout_s, return_when=asyncio.FIRST_COMPLETED)
    pending = {w for w in waiters if not w.done()}
    if pending:
        reason = "launcher_signal" if stop_event.is_set() else "wall_timeout"
        state["timeout_triggered"] = reason == "wall_timeout"
        state["stopped_by_signal"] = reason == "launcher_signal"
        for cell, _, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = f"{reason}_sigterm"
                proc.send_signal(signal.SIGTERM)
        save()
        done, pending = await asyncio.wait(pending, timeout=grace_s)
        for cell, _, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = f"{reason}_sigkill"
                proc.kill()
        if pending:
            await asyncio.wait(pending)
    stop_task.cancel()
    # stop any background job still running in this campaign's workspaces
    for info in plan["cells"]:
        jobs = Path(info["workspace"]) / "jobs"
        if jobs.is_dir():
            for jd in jobs.iterdir():
                if jd.is_dir() and not (jd / "exit_code").exists():
                    (jd / "cancel").write_text("campaign finished", encoding="utf-8")
    end_src = source_manifest()
    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    state["status"] = "completed"
    state["source_unchanged_during_run"] = end_src["tree_sha256"] == plan["source_tree_sha256_at_launch"]
    save()
    append_manifest({"event": "finish", "utc": state["finished_utc"], "source_tree_sha256": end_src["tree_sha256"],
                     "source_unchanged_during_run": state["source_unchanged_during_run"]})
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign-dir", required=True, type=Path)
    ap.add_argument("--max-cycles", type=int, default=55)
    ap.add_argument("--wall-timeout", type=int, default=36000)
    ap.add_argument("--grace-seconds", type=int, default=960)
    ap.add_argument("--stagger-seconds", type=int, default=30)
    ap.add_argument("--sandbox-seconds", type=int, default=900)
    ap.add_argument("--sandbox-memory-mb", type=int, default=1280)
    ap.add_argument("--llm-timeout", type=int, default=900)
    ap.add_argument("--cells", nargs="*", default=None)
    ap.add_argument("--prepare-only", action="store_true")
    args = ap.parse_args()
    if not (args.campaign_dir / "campaign_plan.json").exists():
        if args.campaign_dir.exists():
            raise SystemExit(f"{args.campaign_dir} exists without campaign_plan.json: remove it first")
        plan = prepare_campaign(args.campaign_dir, max_cycles=args.max_cycles, sbx_time=args.sandbox_seconds,
                                sbx_mem=args.sandbox_memory_mb, llm_timeout=args.llm_timeout,
                                wall_timeout=args.wall_timeout, cells_filter=args.cells)
        print(f"Prepared {len(plan['cells'])} cells in {args.campaign_dir}", flush=True)
    if args.prepare_only:
        return 0
    state = asyncio.run(run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds,
                                     stagger_s=args.stagger_seconds))
    print(json.dumps({"status": state["status"], "source_unchanged_during_run": state.get("source_unchanged_during_run"),
                      "cells": {c: {k: v[k] for k in ("exit_code", "stopped_by")} for c, v in state["cells"].items()}},
                     indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
