"""Run one bounded native AMY code-authoring architecture pilot."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.run import run_ml_architecture_study as base

CODE_PROTOCOL = os.environ.setdefault("AMY_ML_CODE_PROTOCOL", "pilot-v3")

ARM = os.environ.get("AMY_ML_CODE_ARM", "open_no_literature")
ARMS = {
    "open_no_literature": {"literature": False, "focus": "Freely edit graph code using measured feedback; seek validation accuracy."},
    "open_literature": {"literature": True, "focus": "Search at most four public sources, bind actual receipt ids to every revision, then encode and ablate concrete architecture ideas."},
    "efficient": {"literature": False, "focus": "Optimize validation accuracy under the enforced 30000-parameter eligibility cap; over-cap candidates are rejected by the evaluator."},
    "experimental": {"literature": True, "focus": "Design an experimental graph topology. Every candidate must combine at least two distinct expanded operators from dilated3, bottleneck, residual3 and se; use literature receipts and measured ablations."},
}
if ARM not in ARMS:
    raise ValueError("AMY_ML_CODE_ARM must be one of: " + ", ".join(ARMS))

EXPERIMENTAL = ARM == "experimental"
FIRST_NODE = "residual3" if EXPERIMENTAL else "conv3"
SECOND_NODE = "se" if EXPERIMENTAL else "sep3"
MIN_TRIALS, MIN_DESCENDANTS, MIN_DEPTH, PROMOTIONS, MAX_TRIALS, CONFIRM_EPOCHS = (
    (18, 12, 3, 4, 24, 16) if EXPERIMENTAL else (12, 8, 2, 3, 16, 12))
ARM_MAX_CYCLES = 240 if EXPERIMENTAL else 180
ARM_MAX_TRANSPORT = 290 if EXPERIMENTAL else 220

CONTRACT = f"""Run a real persistent neural-architecture code-authoring pilot through native Atlas
ml_code_architecture_lab, domain mathematics, using only deepseek-v4.1-flash. Arm: {ARM}.
{ARMS[ARM]['focus']}

First call status, then baseline. Candidate programs are Python source strings with exactly this form:
MODEL = graph(stem=16, activation=\"relu\", norm=True, dropout=0.0, head=\"spatial\", nodes=[
    node(inputs=[-1], merge=\"add\", op=\"{FIRST_NODE}\", channels=32, pool=True),
    node(inputs=[0], merge=\"add\", op=\"{SECOND_NODE}\", channels=64, pool=True),
])
Write them with write(source,parents,rationale,literature_receipts), which creates an immutable candidate.py revision. Then
call evaluate(revision). If writing fails, diagnose the exact error and submit a corrected new revision.
literature_receipts must be [] in no-literature arms. In literature-enabled arms it must contain one to four
receipt ids returned by successful search_literature calls; fabricated or missing ids are rejected.
Use inspect on revisions or measured trial ids. Parents must be actual measured screening ids: [] is fresh,
one id a mutation, two ids a crossover. The source may change topology, connections, merge, operator,
channels, pooling, stem, activation, normalization, dropout and head. Only graph/node constructors exist.
Operators include conv3/5, sep3/5, pointwise, avg3, dilated3, bottleneck, residual3 and se.
The candidate workspace is writable; evaluator, dataset, validation and held-out test are inaccessible.

Screening uses 4 epochs; confirmation uses {CONFIRM_EPOCHS} epochs. Complete at least {MIN_TRIALS} distinct screenings, at least
{MIN_DESCENDANTS} measured descendants, lineage depth >={MIN_DEPTH} and exactly
{PROMOTIONS} longer promotions. The finite cap is {MAX_TRIALS} screenings. Before the cap, finalize also requires six
proposals without >=0.2 percentage-point screening improvement. Promote diverse candidates based only on
validation evidence. After finalize, repeatedly call advance: it runs preregistered random controls and
then the one-way held-out test. Never call a candidate a random control; controls are generated only by
the trusted tool after selection lock. A terminal incomplete receipt is an honest result.

This is a small Fashion-MNIST pilot, not evidence of general architecture-search superiority or novelty.
Use measured ids and hashes, distinguish code revisions from training trials, and report errors and
corrections. Only run_scientific_tool, think_more, decompose_goal, finish_session{', search_literature' if ARMS[ARM]['literature'] else ''}
are enabled. Do not use experiment/run_script or alter any source outside the candidate workspace.
Maximum {ARM_MAX_CYCLES} cycles, {ARM_MAX_TRANSPORT} model calls and six hours; the final two hours are reserved for controls.
Finish only after a sealed completed or incomplete terminal receipt, copying its quantitative_summary exactly.
"""

base.LAB_TOOL = "ml_code_architecture_lab"
base.LAB_MODULE = "ml_code_architecture_lab"
base.CONTRACT = CONTRACT
base.BASE_CONTRACT = CONTRACT
base.DURATION_SECONDS = 21600
base.MAX_CYCLES = ARM_MAX_CYCLES
base.MAX_TRANSPORT_ATTEMPTS = ARM_MAX_TRANSPORT
base.LITERATURE_ENABLED = ARMS[ARM]["literature"]
base.MAX_LITERATURE_SEARCHES = 5 if EXPERIMENTAL else 4
base.EXTRA_SOURCES = [Path(__file__).resolve(),
                      base.ROOT / "atlas/app/ml_code_architecture_lab.py",
                      base.ROOT / "scripts/verify/verify_ml_code_architecture_lab.py",
                      base.ROOT / "scripts/run/run_ml_candidate_replication.py",
                      base.ROOT / "scripts/verify/verify_ml_candidate_replication.py"]


async def preflight_code(directory: Path):
    """Exercise initialization plus receipt-bound write and real training."""
    await base.preflight(directory)
    from core.atlas_tools import AtlasTools, assess_tool_output
    receipt = {"schema": "amy.literature_receipt.v1", "id": "literature-preflight",
               "sequence": 1, "query": "preflight only", "domain": "computer_science",
               "result": {"papers": [], "preflight_fixture": True}}
    receipt_path = directory / "lab/literature-receipts.jsonl"
    receipt_path.write_text(json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n")
    source = '''MODEL = graph(stem=8, activation="relu", norm=True, dropout=0.0, head="avg", nodes=[
 node(inputs=[-1], merge="add", op="residual3", channels=8, pool=True),
 node(inputs=[0], merge="add", op="se", channels=16, pool=True),
])'''
    atlas = AtlasTools(); outputs = []
    try:
        requests = [
            {"operation": "write", "source": source, "parents": [], "rationale": "Full code-path preflight",
             "literature_receipts": ["literature-preflight"]},
            {"operation": "evaluate", "revision": "revision-001"},
        ]
        for request in requests:
            query = json.dumps(request)
            output = await atlas.run_scientific_tool(base.LAB_TOOL, query, "mathematics")
            assessment = assess_tool_output(output, tool_name=base.LAB_TOOL, tool_input=query)
            parsed = json.loads(output)
            if not assessment["usable"] or parsed.get("status") == "error":
                raise RuntimeError("code preflight failed: " + output)
            outputs.append({"request": request, "output": parsed, "assessment": assessment})
        base.write(directory / "code-preflight.json", outputs)
        print(json.dumps({"code_preflight": "passed", "revision": "revision-001",
                          "trial": outputs[-1]["output"]["laboratory_result"]["trial"]["id"]}))
    finally:
        await atlas.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "preflight", "preflight-code", "execute", "verify-sources", "close-incomplete"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--reason", default="operator_resource_limit")
    args = parser.parse_args()
    directory = args.directory.resolve()
    os.environ["AMY_ML_LITERATURE_RECEIPTS"] = str(directory / "lab" / "literature-receipts.jsonl")
    if args.operation == "prepare":
        base.prepare(directory)
        protocol = json.loads((directory / "protocol.json").read_text())
        protocol.update(code_arm=ARM, code_protocol=CODE_PROTOCOL, screen_epochs=4, confirm_epochs=CONFIRM_EPOCHS,
                        control_reserve_seconds=7200 if EXPERIMENTAL else 5400,
                        selection_parameter_cap=30000 if ARM == "efficient" else None,
                        required_distinct_expanded_operators=2 if EXPERIMENTAL else 0,
                        max_literature_searches=(5 if EXPERIMENTAL else 4) if ARMS[ARM]["literature"] else 0)
        base.write(directory / "protocol.json", protocol)
        # prepare() hashed protocol as additional evidence but not in the source manifest.
        print(json.dumps({"prepared": str(directory), "model": base.MODEL, "arm": ARM}))
        return 0
    if args.operation == "verify-sources":
        print(json.dumps({"source_files_unchanged": base.verify_sources(directory)}))
        return 0
    if args.operation == "close-incomplete":
        return base.close_incomplete(directory, args.reason)
    if args.operation == "preflight-code":
        return asyncio.run(preflight_code(directory)) or 0
    return asyncio.run(base.preflight(directory) if args.operation == "preflight" else base.execute(directory)) or 0


if __name__ == "__main__":
    raise SystemExit(main())
