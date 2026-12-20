#!/usr/bin/env python3
"""Fork pass-04-shannon-sota states, seed FrontierBoard at AMY o=322 SOTA, and launch 3 split kimi-k3.1-pro agents."""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.frontier_board import FrontierBoard  # noqa: E402
from core.sota_seeds.shannon_c7_sota import (  # noqa: E402
    AMY_I10_367,
    AMY_I10_PAIRS,
    AMY_O322_M40,
    AMY_O322_RATE,
    AMY_O322_X,
    POLAK_SCHRIJVER_367,
    SHANNON_C7_PASS05_BASELINES,
    YU_GAO_PAIRS,
    YU_GAO_PH,
    YU_GAO_PV,
    build_yu_gao_i12,
    verify_c7_independent_set,
    verify_yu_gao_gadget,
)

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
DEFAULT_PARENT_DIR = ROOT / "output" / "amy-portfolio-pass-20261209" / "pass-04-shannon-sota"

SHANNON_TOOLS = [
    "lean4_prove_certificate",
    "math_repository_discovery",
    "graph_theory",
    "conjecture_engine",
    "sequence_analyzer",
]

SPLIT3_CELLS: list[dict] = [
    {
        "cell": "focus-01",
        "parent_cell": "sota-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SUBPROBLEM A (Beat o = 322 on POLAK_SCHRIJVER_367 t=8 Starting from AMY_O322_X): "
            "Current world record (A.M.Y pass-04, Lean 4 kernel verified) is Theta(C_7) >= 3.258805369885465573... "
            "from POLAK_SCHRIJVER_367 (a=367, t=8) and AMY_O322_X (s=367, o=322, h=26, v=19, both=0). "
            "Import `from core.sota_seeds.shannon_c7_sota import POLAK_SCHRIJVER_367, YU_GAO_PAIRS, "
            "YU_GAO_PH, YU_GAO_PV, AMY_O322_X, verify_yu_gao_gadget, eval_yu_gao_dp`. "
            "Exact thresholds beating 3.258805369885465573: (s=367, o>=323), (s=366, o>=345), (s=365, o>=359), or (s>=368, o>=113). "
            "DO NOT rerun the exhausted D_7 wr S_5 orbit of AMY_O322_X on baseline (PH0, PV0) (dead end DE[10]). "
            "Instead: (a) sweep all other 31 valid independent complementary transversal partitions (PH', PV') of YU_GAO_PAIRS "
            "with dedicated 3-worker CP-SAT (`num_search_workers=3`) / LNS (r=4..30) + conflict-guided tabu search over "
            "C_7^5 \\ (N(PH') intersect N(PV')), and (b) test multi-vertex swaps (r=2..8) around AMY_O322_X targeting V union H -> O promotions."
        ),
        "subgoals": [
            "Enumerate all 31 non-baseline valid independent complementary transversal partitions (PH', PV') of YU_GAO_PAIRS and score allowed O/H/V subgraphs.",
            "Run 3-worker CP-SAT warm-started from AMY_O322_X & fresh LNS (r=4..30) across top (PH', PV') partitions targeting (s=367, o>=323), (s=366, o>=345), or (s=365, o>=359).",
            "Execute targeted multi-vertex swap/tabu search (r=2..8) around AMY_O322_X promoting V/H vertices into O without violating both=0.",
            "Publish any gadget strictly beating 3.258805369885465573 to frontier_candidate.json and record genuinely exhausted partitions to frontier_dead_end.json.",
        ],
    },
    {
        "cell": "focus-02",
        "parent_cell": "sota-02",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SUBPROBLEM B (Joint Optimization of (I', t>=9..12, PH', PV', X') from Verified AMY_I10_367 Seed): "
            "Import `from core.sota_seeds.shannon_c7_sota import AMY_I10_367, AMY_I10_PAIRS, verify_yu_gao_gadget, eval_yu_gao_dp`. "
            "AMY_I10_367 is a verified 367-set in C_7^5 with t=10 verified private pairs (AMY_I10_PAIRS). "
            "Exact thresholds strictly beating A.M.Y's o=322 record (3.258805369885465573): "
            "t=9: (s=367, o>=309) | (s=366, o>=336) | (s=365, o>=353); "
            "t=10: (s=367, o>=293) | (s=366, o>=324) | (s=365, o>=345); "
            "t=11: (s=367, o>=276) | (s=366, o>=311); "
            "t=12: (s=367, o>=257) | (s=366, o>=296). "
            "DO NOT merely apply dihedral shifts of YU_GAO_X (dead ends DE[07], DE[08], DE[17]). Instead: "
            "(a) enumerate valid independent complementary transversal partitions (PH', PV') of AMY_I10_PAIRS and rank by allowed graph size and |O_allowed|; "
            "(b) run dedicated 3-worker CP-SAT (`num_search_workers=3`) + fast NumPy/bitset tabu/LNS from scratch and warm-started to build X' hitting (s=367, o>=293) or (s=366, o>=324); "
            "(c) search 2/3-swap neighbors of AMY_I10_367 achieving t=11 or t=12 private pairs and optimize X' on them."
        ),
        "subgoals": [
            "Enumerate all valid independent complementary transversal partitions (PH', PV') on AMY_I10_PAIRS (t=10) and rank by |C_7^5 \\ (N(PH') ∩ N(PV'))| and |O_allowed|.",
            "Run 3-worker CP-SAT MWIS + NumPy/bitset tabu & LNS from scratch and warm-started on top t=10 transversal partitions targeting (s=367, o>=293) or (s=366, o>=324).",
            "Search 2- and 3-swap neighbors of AMY_I10_367 achieving t=11 or t=12 private pairs and optimize auxiliary set X' via 3-worker CP-SAT.",
            "Publish any gadget strictly beating 3.258805369885465573 to frontier_candidate.json and record exhausted regimes to frontier_dead_end.json.",
        ],
    },
    {
        "cell": "focus-03",
        "parent_cell": "sota-04",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SUBPROBLEM C (Direct C_7^10 Patching Beyond 134,753 OR Direct C_7^5 Jump >= 368): "
            "Import `from core.sota_seeds.shannon_c7_sota import POLAK_SCHRIJVER_367, AMY_I10_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X, build_yu_gao_i12, verify_c7_independent_set, verify_yu_gao_gadget, eval_yu_gao_dp`. "
            "Two disjoint direct breakthrough tracks (do NOT rerun exhausted small scopes: r<=2, <=5 additions with <=4 neighbors, bipartite Konig crossover, or linear GF(7) subspaces): "
            "(1) Direct C_7^10 patching: construct the 134,753-vertex 10D witness I_12 = build_yu_gao_i12(POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X), "
            "profile conflict degrees / slack pockets around the B/C transversal seam and H/V boundary fibers in Z_7^10, and run localized 3-worker CP-SAT ruin-and-recreate (r=1..15) targeting |I_10D| >= 134,754 (or 10D gadget parameters beating 3.25880537 via eval_yu_gao_dp(..., dim=10)); "
            "(2) Direct C_7^5 >= 368: explore non-bipartite 3-way recombination / multi-swap tabu (>20 moves) paired with 3-worker CP-SAT box-clique exact completion on r=15..40 conflict clusters around POLAK_SCHRIJVER_367 and AMY_I10_367."
        ),
        "subgoals": [
            "Construct 134,753-vertex I_12 in C_7^10 from AMY_O322_X and profile local slack pockets and conflict degrees along the B/C seam and H/V fibers.",
            "Run localized 3-worker CP-SAT ruin-and-recreate (r=1..15) in C_7^10 neighborhoods around slack seams targeting >= 134,754 independent vertices.",
            "Explore non-bipartite 3-way recombination & deep multi-swap tabu (>20 moves) with 3-worker CP-SAT completion (r=15..40) on POLAK_SCHRIJVER_367 and AMY_I10_367 targeting >= 368 in C_7^5.",
            "Publish verified >= 134,754 (C_7^10) or >= 368 (C_7^5) witnesses to frontier_candidate.json and record exhausted regimes to frontier_dead_end.json.",
        ],
    },
]

SPLIT3_CONTRACT = """SOTA-SEEDED SPLIT-3 COORDINATED CAMPAIGN CONTRACT ({cell} | Model: {model} | Parent: {parent_cell}):
1. LIVE SHARED FRONTIER BOARD (`Shared Verified Frontier Board & SOTA Baselines`):
   - WORLD RECORD TO BEAT: **A.M.Y pass-04 Lean 4 verified o=322** -> Theta(C_7) >= **3.258805369885465573...** (NOT 3.2587891539!). Base gadget: (a=367, t=8, s=367, o=322, h=26, v=19) yielding M_40 in C_7^200.
   - 10D baseline: **C_7^10 >= 134,753** (explicit witness via `build_yu_gao_i12(..., AMY_O322_X)`).
   - NEVER repeat any of the inherited dead ends on FrontierBoard (`DE[00]..`).
2. VERIFIED SEEDS & HELPERS IN SANDBOX PYTHON:
   `from core.sota_seeds.shannon_c7_sota import POLAK_SCHRIJVER_367, POLAK_SCHRIJVER_367_FLAT, AMY_I10_367, AMY_I10_PAIRS, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, YU_GAO_X, AMY_O322_X, AMY_O322_M40, AMY_O322_RATE, build_yu_gao_i12, verify_c7_independent_set, verify_yu_gao_gadget, eval_yu_gao_dp`
3. HOST-VERIFIED FRONTIER BOARD PUBLISHING:
   Write strict advances to `frontier_candidate.json` (up to 8 MB supported for 10D witnesses):
   - `{{"candidate_type": "c7_independent_set", "dim": 5, "vertices": [...]}}` (or `"dim": 10`)
   - `{{"candidate_type": "yu_gao_gadget", "dim": 5, "I": [...], "pairs": [...], "PH": [...], "PV": [...], "X": [...]}}`
   Write exhausted families/scopes to `frontier_dead_end.json` (`{{"family": "...", "reason": "..."}}`).
4. DO NOT CELEBRATE SUB-RECORD NUMBERS OR RETEST DEAD ENDS:
   Anything <= 3.258805369885465573 in capacity rate, <= 367 in C_7^5, or <= 134,753 in C_7^10 does NOT advance the frontier.
5. macOS SANDBOX RESOURCES (`max_execution_time=360s`, `max_cpu_workers=3`, `max_memory_mb=3072` with active RSS watchdog):
   - Set `solver.parameters.num_search_workers = 3` and keep `solver.parameters.max_time_in_seconds <= 300.0` (`RLIMIT_CPU` is scaled for 3 workers).
   - Keep peak RSS comfortably below 2,600 MB (avoid dense all-pairs graphs when |V| > 5,000; use box-cliques / coordinate projections / hash maps).
   - Do NOT call `subprocess`, `exec(`, `eval(`, `importlib`, or read `blobs/*.bin`. Print `< 4,000` chars to stdout.
6. STRICT LEAN 4 BUDGET RULE:
   Only call `lean4_prove_certificate` AFTER host verification confirms a strict advance above `3.258805369885465573`, `>= 368` in C_7^5, or `>= 134,754` in C_7^10.
7. Budget (36 cycles, wall timeout 7,200s): Pivot immediately upon `MANDATORY STRATEGY PIVOT` or 5 stalled cycles. Call `finish_session` around cycles 34-36 (or upon achieving a verified advance)."""


def _seed_frontier_board(
    parent_dir: Path, campaign_dir: Path, extra_boards: list[Path] | None = None
) -> dict:
    board = FrontierBoard(campaign_dir / "frontier_board.json", sota_baselines=SHANNON_C7_PASS05_BASELINES)
    v367 = verify_c7_independent_set(POLAK_SCHRIJVER_367, 5)
    assert v367["valid"] and v367["size"] == 367

    g_amy = verify_yu_gao_gadget(
        POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X, dim=5, max_k=45
    )
    assert g_amy["valid"] and int(g_amy["best_M"]) == AMY_O322_M40

    i12_10d = build_yu_gao_i12(POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, AMY_O322_X)
    assert len(i12_10d) == 134753

    board.record_verified_result(
        target="C_7^4",
        value=106,
        kind="lower_bound",
        cell="pass-03/shannon-deep-01",
        experiment_id="mathematics_lean4_prove_certificate_20261209_230429",
        verifier="pass-03_lean4+python",
        verified_independently=True,
        lean_experiment_id="mathematics_lean4_prove_certificate_20261209_230429",
        rate=106 ** 0.25,
        notes="Verified in pass-03; 2 below Vesel-Zerovnik 2002 SOTA (108).",
    )
    board.record_verified_result(
        target="C_7^5",
        value=367,
        kind="lower_bound",
        cell="sota_seed:polak_schrijver_2018",
        experiment_id="arXiv:1808.07438",
        verifier="host_c7_independent_verifier",
        verified_independently=True,
        witness_sha256=v367["sha256"],
        rate=v367["rate"],
        notes="Polak & Schrijver (2018) 367-word seed in core.sota_seeds.shannon_c7_sota.",
    )
    board.record_verified_result(
        target="C_7^10",
        value=134753,
        kind="lower_bound",
        cell="pass-04/sota-01",
        experiment_id="c8893b7117c701b93afa6f4eb4cb7b08_bfe920e531c6",
        verifier="host_yu_gao_i12_builder",
        verified_independently=True,
        witness_sha256=g_amy["sha256"],
        rate=134753 ** 0.1,
        notes="Explicit 134,753-vertex I_12 in C_7^10 via build_yu_gao_i12(..., AMY_O322_X).",
    )
    board.record_verified_result(
        target="capacity_rate",
        value=AMY_O322_RATE,
        kind="lower_bound",
        cell="pass-04/sota-01",
        experiment_id="c8893b7117c701b93afa6f4eb4cb7b08_bfe920e531c6",
        verifier="lean4_kernel+host_yu_gao_gadget_verifier",
        verified_independently=True,
        witness_sha256=g_amy["sha256"],
        lean_experiment_id="amy_c7_record_o322.lean",
        rate=AMY_O322_RATE,
        notes="A.M.Y pass-04 Lean 4 verified o=322 (367,8,367,322,26,19), M_40 in C_7^200.",
    )

    board_paths: list[Path] = []
    parent_board_path = parent_dir / "frontier_board.json"
    if parent_board_path.is_file():
        board_paths.append(parent_board_path)
    for extra in extra_boards or []:
        ep = Path(extra).resolve()
        if ep.is_file() and ep not in board_paths:
            board_paths.append(ep)
    for bpath in board_paths:
        snap = json.loads(bpath.read_text(encoding="utf-8"))
        for de in snap.get("dead_ends", []):
            board.record_dead_end(
                family=str(de.get("family", "")),
                reason=str(de.get("reason", "")),
                cell=str(de.get("cell", "inherited")),
                experiment_id=str(de.get("experiment_id", "")),
            )
    return board.snapshot()


def _copy_parent_state(parent_dir: Path, cell_dir: Path, slug: str, cell_subgoals: list[str]) -> dict:
    src_mission = parent_dir / "data" / "missions" / slug
    dst_mission = cell_dir / "data" / "missions" / slug
    dst_mission.parent.mkdir(parents=True, exist_ok=True)
    if src_mission.exists():
        shutil.copytree(src_mission, dst_mission)
    else:
        dst_mission.mkdir(parents=True, exist_ok=True)

    src_exp = parent_dir / "data" / "experiments"
    dst_exp = cell_dir / "data" / "experiments"
    if src_exp.exists():
        shutil.copytree(src_exp, dst_exp)
    else:
        dst_exp.mkdir(parents=True, exist_ok=True)

    src_ev = parent_dir / "data" / "execution_evidence"
    dst_ev = cell_dir / "data" / "execution_evidence"
    if src_ev.exists():
        shutil.copytree(src_ev, dst_ev)
    else:
        dst_ev.mkdir(parents=True, exist_ok=True)

    src_skills = parent_dir / "data" / "skill_library"
    dst_skills = cell_dir / "data" / "skill_library"
    if src_skills.exists():
        shutil.copytree(src_skills, dst_skills)
    else:
        dst_skills.mkdir(parents=True, exist_ok=True)

    for sub in ("logs", "reports", "papers", "sandbox/scripts"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)

    subgoals = []
    now = time.time()
    for idx, text in enumerate(cell_subgoals):
        subgoals.append(
            {
                "id": uuid.uuid4().hex[:8],
                "description": str(text).strip(),
                "parent_id": None,
                "status": "active",
                "priority": round(max(0.55, 0.95 - 0.05 * idx), 2),
                "created_at": now,
                "completed_at": None,
                "retired_at": None,
                "retirement_reason": "",
                "depth": 1,
                "result": "",
                "attempts": 0,
                "max_attempts": 8,
            }
        )
    gs_path = dst_mission / "goal_stack.json"
    gs_path.write_text(
        json.dumps({"mission_id": None, "mission_goal": "", "subgoals": subgoals}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    origin_runs = sorted(p.name for p in dst_ev.glob("run_*") if p.is_dir())
    return {
        "inherited_origin_runs": origin_runs,
        "seeded_subgoals": len(subgoals),
        "inherited_experiments_count": len([p for p in dst_exp.iterdir() if p.is_dir()]),
    }


def prepare_campaign(
    parent_dir: Path,
    campaign_dir: Path,
    *,
    max_cycles: int,
    cells_filter: list[str] | None,
    model_override: str | None = None,
    extra_frontier_boards: list[Path] | None = None,
) -> dict:
    parent_dir = parent_dir.resolve()
    campaign_dir = campaign_dir.resolve()
    campaign_dir.mkdir(parents=True, exist_ok=False)

    audit_path = parent_dir / "sha256_manifest_and_audit.json"
    parent_audit = json.loads(audit_path.read_text(encoding="utf-8"))
    by_parent = {c["cell"]: c for c in parent_audit["cells"]}
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))

    board_snap = _seed_frontier_board(parent_dir, campaign_dir, extra_boards=extra_frontier_boards)
    frontier_board_path = str(campaign_dir / "frontier_board.json")

    selected = [s for s in SPLIT3_CELLS if not cells_filter or s["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")

    manifest_cells = []
    for spec in selected:
        parent_id = spec["parent_cell"]
        parent_info = by_parent[parent_id]
        parent_cell_dir = parent_dir / parent_id
        slug = parent_info["slug"]
        cell_model = model_override or spec["model"]

        cell_dir = campaign_dir / spec["cell"]
        cell_dir.mkdir(parents=True, exist_ok=False)
        inherited = _copy_parent_state(parent_cell_dir, cell_dir, slug, spec["subgoals"])

        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {
            "goal": spec["goal"],
            "description": f"[{spec['cell']} | {cell_model}] Split-3 SOTA {spec['problem']} (cont. {parent_id})",
            "urgency": "high",
        }
        cfg["llm"].update(
            {
                "provider": "ollama_cloud",
                "base_url": "https://ollama.com/api",
                "max_concurrency": 1,
                "total_timeout": 480,
                "read_timeout": 480,
                "tool_observation_mode": "certified_summary",
                "experiment_receipt_context": True,
            }
        )
        cfg["llm"]["reasoner"] = {
            "model": cell_model,
            "temperature": 0.4,
            "max_tokens": spec["max_tokens_reasoner"],
            "recovery_max_tokens": 16384,
            "num_ctx": 131072,
            "think": spec["think_reasoner"],
        }
        cfg["llm"]["fast"] = {
            "model": cell_model,
            "temperature": 0.2,
            "max_tokens": 6144,
            "num_ctx": 65536,
            "think": False,
        }
        cfg["llm"]["reflection"] = {
            "max_tokens": 12288,
            "think": False,
        }
        cfg["atlas"] = {
            "model": cell_model,
            "peer_review_timeout_seconds": 150,
        }
        cfg["heartbeat"] = {
            "cell_id": spec["cell"],
            "frontier_board_path": frontier_board_path,
            "sota_baselines": SHANNON_C7_PASS05_BASELINES,
            "stagnation_pivot_cycles": 5,
            "max_cycles": max_cycles,
            "base_interval_seconds": 1,
            "focused_interval_seconds": 1,
            "idle_interval_seconds": 2,
            "max_cycles_before_reflection": 6,
            "memory_checkpoint_interval": 6,
            "continuous_mission": False,
            "require_tool_certificate": False,
            "require_session_synthesis_validation": False,
            "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24,
            "experiment_receipt_projection": "legacy",
            "allowed_actions": [
                "research",
                "search_literature",
                "experiment",
                "run_scientific_tool",
                "decompose_goal",
                "create_skill",
                "think_more",
                "finish_session",
            ],
            "allowed_scientific_tools": spec["tools"],
            "operating_contract": SPLIT3_CONTRACT.format(
                cell=spec["cell"],
                model=cell_model,
                parent_cell=parent_id,
            ),
        }
        cfg["evidence"] = {
            "enabled": True,
            "root": "./data/execution_evidence",
            "provenance_per_run": False,
        }
        cfg["memory"].update(
            {
                "namespace_by_mission": True,
                "mission_namespace": slug,
                "mission_memory_root": "./data/missions",
                "vector_db_path": "./data/chromadb",
                "knowledge_graph_path": "./data/knowledge_graph.json",
                "episodic_log_path": "./data/episodic_memory.jsonl",
                "max_episodic_before_consolidation": 1000,
                "belief_confidence_threshold": 0.3,
            }
        )
        cfg["skills"] = {
            "library_path": "./data/skill_library",
            "max_retrieval": 5,
            "use_embedding_recall": False,
        }
        cfg["research"] = {
            "max_papers_per_search": 6,
            "sources": ["arxiv", "semantic_scholar"],
            "download_pdfs": False,
        }
        cfg["communication"] = {
            "method": "file",
            "breakthrough_threshold": 0.6,
            "report_path": "./reports/",
            "max_reports_per_day": 5,
        }
        cfg["sandbox"] = {
            "enabled": True,
            "use_docker": False,
            "require_isolation": False,
            "allow_network": False,
            "allow_subprocess": False,
            "max_execution_time": 360,
            "max_cpu_workers": 3,
            "max_memory_mb": 3072,
            "allowed_languages": ["python"],
        }
        cfg["logging"] = {
            "level": "INFO",
            "thought_log_path": "./logs/stream_of_consciousness.jsonl",
            "action_log_path": "./logs/actions.jsonl",
        }

        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        cfg_path = cell_dir / "config.yaml"
        cfg_path.write_bytes(cfg_bytes)
        manifest_cells.append(
            {
                "cell": spec["cell"],
                "parent_cell": parent_id,
                "parent_root_sha256": (parent_info.get("evidence") or {}).get("root_sha256"),
                "slug": slug,
                "title": f"{spec['problem']} ({spec['cell']} | Split-3 SOTA)",
                "discipline": spec["problem"],
                "model": cell_model,
                "think_reasoner": spec["think_reasoner"],
                "cell_dir": str(cell_dir),
                "config_path": str(cfg_path),
                "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
                "max_cycles": max_cycles,
                "tools": spec["tools"],
                "inherited": inherited,
            }
        )

    plan = {
        "schema": "amy.sota_split3_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "parent_campaign_dir": str(parent_dir),
        "model_override": model_override,
        "frontier_board_path": frontier_board_path,
        "frontier_board_initial_records": list((board_snap.get("verified_records") or {}).keys()),
        "frontier_board_initial_dead_ends": len(board_snap.get("dead_ends") or []),
        "max_cycles": max_cycles,
        "cells": manifest_cells,
    }
    (campaign_dir / "campaign_plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return plan


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    if (campaign_dir / "campaign_run.json").exists():
        raise FileExistsError("Campaign already started in this directory")

    base_env = dict(os.environ)
    base_env.update(
        {
            "PYTHONPATH": str(ROOT),
            "AMY_MAX_CONCURRENT_LLM_CALLS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )

    state = {
        "schema": "amy.sota_split3_pass.run.v1",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "wall_timeout_seconds": wall_timeout_s,
        "status": "running",
        "cells": {},
    }
    children = []
    for cell_info in plan["cells"]:
        cell = cell_info["cell"]
        cell_dir = Path(cell_info["cell_dir"])
        log_file = (cell_dir / "amy_stdout.log").open("wb")
        proc = await asyncio.create_subprocess_exec(
            str(VENV_PYTHON),
            "-B",
            str(AMY_ENTRY),
            "--config",
            str(cell_info["config_path"]),
            cwd=str(cell_dir),
            env=base_env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        log_file.close()
        children.append((cell, proc))
        state["cells"][cell] = {
            "pid": proc.pid,
            "model": cell_info["model"],
            "parent_cell": cell_info["parent_cell"],
            "slug": cell_info["slug"],
            "exit_code": None,
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "finished_utc": None,
        }
    (campaign_dir / "campaign_run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    async def wait_one(cell: str, proc) -> None:
        rc = await proc.wait()
        state["cells"][cell]["exit_code"] = rc
        state["cells"][cell]["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (campaign_dir / "campaign_run.json").write_text(
            json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%SZ')}] {cell} exited rc={rc}", flush=True)

    try:
        await asyncio.wait_for(
            asyncio.gather(*(wait_one(cell, proc) for cell, proc in children)),
            timeout=wall_timeout_s,
        )
    except asyncio.TimeoutError:
        state["timeout_triggered"] = True
        for _, proc in children:
            if proc.returncode is None:
                proc.send_signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(
                asyncio.gather(*(wait_one(c, p) for c, p in children if p.returncode is None)),
                timeout=grace_s,
            )
        except asyncio.TimeoutError:
            for _, proc in children:
                if proc.returncode is None:
                    proc.kill()
            await asyncio.gather(*(p.wait() for _, p in children))

    for cell, proc in children:
        state["cells"][cell]["exit_code"] = proc.returncode
        if state["cells"][cell]["finished_utc"] is None:
            state["cells"][cell]["finished_utc"] = datetime.now(timezone.utc).isoformat()

    state["status"] = "finished"
    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    (campaign_dir / "campaign_run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--parent-dir", type=Path, default=DEFAULT_PARENT_DIR)
    p_prep.add_argument("--campaign-dir", required=True, type=Path)
    p_prep.add_argument("--max-cycles", type=int, default=36)
    p_prep.add_argument("--cells", default=None)
    p_prep.add_argument("--model", default=None)
    p_prep.add_argument("--extra-frontier-board", action="append", type=Path, default=None)

    p_run = sub.add_parser("run")
    p_run.add_argument("--campaign-dir", required=True, type=Path)
    p_run.add_argument("--wall-timeout", type=int, default=7200)
    p_run.add_argument("--grace-seconds", type=int, default=400)

    args = parser.parse_args()
    if args.cmd == "prepare":
        cells = [c.strip() for c in args.cells.split(",") if c.strip()] if args.cells else None
        plan = prepare_campaign(
            args.parent_dir,
            args.campaign_dir,
            max_cycles=args.max_cycles,
            cells_filter=cells,
            model_override=args.model,
            extra_frontier_boards=args.extra_frontier_board,
        )
        print(json.dumps({"prepared": str(args.campaign_dir), "cells": [c["cell"] for c in plan["cells"]]}))
        return 0

    state = asyncio.run(
        run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds)
    )
    failed = [c for c, info in state["cells"].items() if info["exit_code"] != 0]
    print(json.dumps({"status": state["status"], "failed_cells": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
