"""
Heartbeat — The cognitive cycle that never stops.

Inspired by:
- Active Inference (continuous perception-action cycle)
- SOAR (propose → evaluate → select → apply operators)
- NELL (24/7 never-ending learning)

Each "beat" is one cycle of cognition:
1. PERCEIVE  — sample senses (time, web events, new data)
2. ATTEND    — global workspace selects what to focus on
3. THINK     — reason about the focused content (recursive)
4. ACT       — execute the chosen action (research, experiment, reflect)
5. LEARN     — update memory and world model
6. REPORT    — if breakthrough detected, communicate
"""
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
from collections import deque
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum

import structlog
from core.execution_evidence import evidence_span, record_event, record_bytes, canonical
from core.runtime_receipts import ReceiptStore, sandbox_receipt, action_succeeded
from core.memory_checkpoint import MemoryCheckpoints

log = structlog.get_logger()


def _action_details(thought: dict) -> dict:
    """Return nested action details only when the model supplied a JSON object."""
    details = thought.get("action_details", {}) if isinstance(thought, dict) else {}
    return details if isinstance(details, dict) else {}


def _action_repetition_key(thought: dict) -> str:
    """Identify the executed request, preserving types and ambiguous input.

    Only scientific tool actions have request-level comparison here. Other
    actions retain the existing action-class repetition policy.
    """
    action = thought.get("action_type", "think_more")
    identity = ["action_type", action]
    if action == "run_scientific_tool":
        details = _action_details(thought)
        value = thought.get("tool_input", details.get("tool_input", ""))
        normalized = ["raw", value]

        def unique(items):
            result = {}
            for key, item in items:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = item
            return result

        def reject_constant(value):
            raise ValueError("nonfinite JSON constant")

        # Do not rewrite the actual request. Large or non-JSON strings keep
        # their exact representation; ambiguous JSON must not alias valid JSON.
        if isinstance(value, str) and len(value) <= 65536:
            try:
                parsed = json.loads(value, object_pairs_hook=unique, parse_constant=reject_constant)
                json.dumps(parsed, allow_nan=False)
                normalized = ["json", parsed]
            except (ValueError, TypeError, RecursionError):
                pass
        identity = ["tool_request_v1", thought.get("tool_name", details.get("tool_name", "")),
                    thought.get("domain", details.get("domain", "mathematics")), normalized]
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=True,
                                    allow_nan=True, default=repr).encode("utf-8")).hexdigest()


_UNVERIFIED_LEGACY_CERT_TOOLS = frozenset({
    "bsd_elliptic_certificate",
    "p_vs_np_complexity_certificate",
    "riemann_zeta_certificate",
    "hodge_variety_certificate",
    "yang_mills_lattice_certificate",
})


def _validate_run_controls(config: dict) -> None:
    if not isinstance(config.get("operating_contract", ""), str):
        raise ValueError("operating_contract must be a string")
    if type(config.get("require_session_synthesis_validation", False)) is not bool:
        raise ValueError("require_session_synthesis_validation must be a boolean")
    if type(config.get("inject_scientific_tool_schemas", False)) is not bool:
        raise ValueError("inject_scientific_tool_schemas must be a boolean")
    profile = config.get("experiment_receipt_projection", "legacy")
    if profile not in ("legacy", "ssh_outward_decimal_v1"):
        raise ValueError("unknown experiment_receipt_projection profile")
    if "max_cycles" in config:
        limit = config["max_cycles"]
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValueError("max_cycles must be a positive integer when supplied")
    for name in ('max_consecutive_decision_failures', 'max_total_decision_failures', 'memory_checkpoint_interval'):
        if name in config and (type(config[name]) is not int or config[name] < 1):
            raise ValueError(f'{name} must be a positive integer')
    if "max_literature_searches" in config:
        limit = config["max_literature_searches"]
        if type(limit) is not int or limit < 0:
            raise ValueError("max_literature_searches must be a non-negative integer")
    for name in ("allowed_actions", "allowed_scientific_tools"):
        if name in config:
            values = config[name]
            if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
                raise ValueError(f"{name} must be a list of non-empty names")


def _memory_snapshot(owner, attribute: str):
    """Snapshot actual state fields, without materializing mock attributes."""
    namespace = getattr(owner, "__dict__", None)
    values = namespace.get(attribute) if isinstance(namespace, dict) else None
    if not isinstance(values, dict):
        return None
    return {key: asdict(value) if is_dataclass(value) and not isinstance(value, type) else value
            for key, value in values.items()}


def _belief_to_research_fact(belief) -> dict:
    """Preserve belief content and source when handing evidence to Atlas."""
    if all(hasattr(belief, attr) for attr in ("subject", "predicate", "obj")):
        return {
            "subject": belief.subject,
            "predicate": belief.predicate,
            "object": belief.obj,
            "confidence": getattr(belief, "confidence", 0.5),
            "source": getattr(belief, "source", "world_model"),
        }
    return {
        "subject": "WorldModelBelief",
        "predicate": "states",
        "object": getattr(belief, "content", str(belief)),
        "confidence": getattr(belief, "confidence", 0.5),
        "source": getattr(belief, "source", "world_model"),
    }


class CognitiveState(Enum):
    PERCEIVING = "perceiving"
    ATTENDING = "attending"
    THINKING = "thinking"
    ACTING = "acting"
    LEARNING = "learning"
    REFLECTING = "reflecting"
    DREAMING = "dreaming"  # consolidating memory when idle


@dataclass
class CognitiveContext:
    """The current state of mind — what A.M.Y is aware of right now."""
    cycle_number: int = 0
    state: CognitiveState = CognitiveState.PERCEIVING
    current_focus: str = ""
    current_goal: str = ""
    surprise_level: float = 0.0  # How unexpected was the last observation
    energy_level: float = 1.0    # Computational budget remaining
    cycles_since_reflection: int = 0
    last_breakthrough_time: float = 0.0
    thoughts: list = field(default_factory=list)


class Heartbeat:
    """
    The infinite cognitive loop.
    Like a heartbeat, it never stops. Each beat is a full cycle of cognition.
    The frequency adapts based on what's happening:
    - Deep focus on promising lead → faster beats
    - Idle reflection → slower beats
    - Breakthrough detected → rapid beats
    """

    def __init__(
        self,
        config: dict,
        world_model,
        goal_stack,
        curiosity,
        reflection,
        reasoning,
        workspace,
        episodic_memory,
        semantic_memory,
        procedural_memory,
        skill_library,
        web_sensor,
        time_sensor,
        breakthrough_detector,
        report_generator,
        self_retrain=None,
    ):
        _validate_run_controls(config)
        self.config = config
        # Operator-supplied run constraints survive model-generated missions.
        # Snapshot once: goal text and later config mutations cannot replace it.
        self._operating_contract = config.get("operating_contract", "")
        self._require_session_synthesis_validation = config.get("require_session_synthesis_validation", False)
        self._session_synthesis_validator = None
        # Optional operator evidence cleanup; never a model decision or a
        # scientific completion validator. Assigned by the bounded launcher.
        self._operator_stop_callback = None
        self._operator_stop_callback_started = False
        self._stop_cleanup_lock = asyncio.Lock()
        self.world_model = world_model
        self.goal_stack = goal_stack
        self.curiosity = curiosity
        self.reflection = reflection
        self.reasoning = reasoning
        self.workspace = workspace
        self.episodic_memory = episodic_memory
        self.semantic_memory = semantic_memory
        self.procedural_memory = procedural_memory
        self.skill_library = skill_library
        self.web_sensor = web_sensor
        self.time_sensor = time_sensor
        self.breakthrough_detector = breakthrough_detector
        self.report_generator = report_generator
        # Self-improvement loop (optional): belief-weight recalibration +
        # meta-review feedback. Driven from _reflect(); guarded so a None (e.g.
        # in tests) is a safe no-op.
        self.self_retrain = self_retrain
        self._reflections_since_retrain = 0
        self._reflections_per_retrain = config.get("reflections_per_retrain", 3)

        self.ctx = CognitiveContext()
        self._running = False
        self._current_interval = config["base_interval_seconds"]
        # Loop detection: track consecutive same-action streaks
        self._last_action_type: str = ""
        self._last_action_key: str | None = None
        self._consecutive_same_action: int = 0
        # Recent search query log (last 20)
        self._recent_queries: list[str] = []
        # This is an enforced operator budget, not prose in the mission prompt.
        self._literature_search_count: int = 0
        # Mission completion detection
        self._mission_complete_streak: int = 0
        self._mission_cycle_count: int = 0
        # Atlas bridge (lazy init)
        self._atlas_bridge = None
        # Atlas tools (lazy init)
        self._atlas_tools = None
        self._scientific_tool_schemas_cache: list[dict] | None = None
        # Hipótesis recientes enviadas a Atlas (para detectar bucle temático)
        self._recent_hypotheses: deque[str] = deque(maxlen=50)
        self._same_hypothesis_count: int = 0
        # Historial de resultados de herramientas científicas para papers
        self._tool_results_history: deque[dict] = deque(maxlen=20)
        # Raw prompt history is bounded; compact receipts survive that eviction.
        episode_path = getattr(episodic_memory, '__dict__', {}).get('log_path')
        receipt_path = config.get('receipt_journal_path')
        if receipt_path is None and episode_path is not None:
            from pathlib import Path
            receipt_path = Path(episode_path).with_name('execution_receipts.jsonl')
        self._receipt_store = ReceiptStore(receipt_path)
        self._experiment_receipts = self._receipt_store.index
        self._memory_checkpoints = MemoryCheckpoints(config.get('memory_checkpoint_interval', 1))
        self._decision_failure_streak = 0
        self._decision_failure_total = 0
        self.stop_reason = None
        self._consecutive_tool_failures: dict[str, int] = {}
        self._cycles_without_verified_gain: int = 0
        board_path = config.get("frontier_board_path")
        if board_path:
            from core.frontier_board import FrontierBoard
            self._frontier_board = FrontierBoard(board_path, sota_baselines=config.get("sota_baselines"))
        else:
            self._frontier_board = None
        # Memory consolidation (the "sleep on it" pass: episodic → semantic
        # patterns + procedural skills). Previously defined but never wired in,
        # so procedural memory stayed permanently empty. Run during reflection,
        # throttled by _reflections_per_consolidation.
        from memory.consolidation import MemoryConsolidation
        self._consolidator = MemoryConsolidation(
            episodic_memory, semantic_memory, procedural_memory
        )
        self._reflections_since_consolidation = 0
        self._reflections_per_consolidation = config.get("reflections_per_consolidation", 3)
        # Runtime metrics: a cheap, always-current observability surface so the
        # loop's health (cycles, errors, action mix, experiment success rate,
        # memory) is visible without grepping logs. See status_snapshot().
        from core.metrics import HeartbeatMetrics
        self.metrics = HeartbeatMetrics()

    def status_snapshot(self) -> dict:
        """Point-in-time view of what A.M.Y is doing and how it's holding up.

        Combines the live cognitive context (cycle, state, focus, goal) with the
        accumulated runtime metrics. JSON-serializable; safe to call anytime."""
        snap = self.metrics.snapshot()
        snap.update({
            "running": self._running,
            "state": self.ctx.state.value if hasattr(self.ctx.state, "value") else str(self.ctx.state),
            "cycle_number": self.ctx.cycle_number,
            "current_goal": self.ctx.current_goal[:200],
            "current_focus": self.ctx.current_focus[:200],
            "current_interval_seconds": self._current_interval,
        })
        return snap

    def _sandbox_config(self) -> dict:
        """Return the sandbox config visible to action executors."""
        sandbox = self.config.get("sandbox")
        if isinstance(sandbox, dict):
            return sandbox
        return {}

    async def _get_scientific_tool_schemas(self) -> list[dict]:
        """Discover live Atlas scientific tool schemas once per Heartbeat when enabled."""
        if not self.config.get("inject_scientific_tool_schemas", False):
            return []
        allowed_actions = self.config.get("allowed_actions")
        if isinstance(allowed_actions, list) and "run_scientific_tool" not in allowed_actions:
            return []
        if self._scientific_tool_schemas_cache is not None:
            return self._scientific_tool_schemas_cache
        try:
            from core.atlas_tools import WEAK_EVIDENCE_TOOLS, get_atlas_tools
            if self._atlas_tools is None:
                self._atlas_tools = get_atlas_tools()
            raw = await self._atlas_tools.describe_tools()
            by_name = {
                str(item["name"]): item
                for item in (raw or [])
                if isinstance(item, dict) and item.get("name")
            }
            allowlist = self.config.get("allowed_scientific_tools")
            if isinstance(allowlist, list):
                schemas = [by_name[name] for name in allowlist if name in by_name]
            else:
                schemas = [
                    item
                    for name, item in sorted(by_name.items())
                    if not name.startswith("service_")
                    and not name.startswith("evidence_corroborate_")
                    and name not in WEAK_EVIDENCE_TOOLS
                    and name not in _UNVERIFIED_LEGACY_CERT_TOOLS
                ]
            self._scientific_tool_schemas_cache = schemas
            return schemas
        except Exception as exc:
            log.warning("heartbeat.tool_schema_discovery_failed", error=str(exc))
            self._scientific_tool_schemas_cache = []
            return []

    async def run(self):
        """Run cognitive cycles, optionally bounded by an operator limit."""
        _validate_run_controls(self.config)
        max_cycles = self.config.get("max_cycles")
        self._running = True
        self.ctx.cycle_number = 0

        # Sync the cognitive context's goal from the goal stack's mission.
        # Without this, ctx.current_goal stays "" for the whole (default,
        # single-mission) run — the reasoner prompt's "## Current Goal" field,
        # the decompose parent, and the paper-topic fallback all saw an empty
        # string. The continuous-mission path sets it on rollover, but the
        # initial mission was never wired through.
        self._sync_current_goal_from_mission()
        self._rehydrate_continuation_context()

        log.info("heartbeat.started", interval=self._current_interval, goal=self.ctx.current_goal[:120])

        while self._running:
            cycle_start = time.monotonic()
            self.ctx.cycle_number += 1

            try:
                await self._beat()
            except Exception as e:
                self.metrics.record_error(str(e))
                log.error("heartbeat.cycle_error", error=str(e), cycle=self.ctx.cycle_number)
                # Don't crash — log and continue. A mind doesn't crash from one bad thought.
                await self.episodic_memory.record(
                    event_type="error",
                    content=f"Cycle {self.ctx.cycle_number} error: {e}",
                    metadata={"cycle": self.ctx.cycle_number},
                )

            # Adaptive timing
            elapsed = time.monotonic() - cycle_start
            self.metrics.record_cycle(elapsed)
            if not self._running:
                break
            if max_cycles is not None and self.ctx.cycle_number >= max_cycles:
                self.stop_reason = "operator_max_cycles"
                record_event("run.limit", {
                    "reason": "operator_max_cycles", "max_cycles": max_cycles,
                    "cycles": self.ctx.cycle_number, "discovery_claim": False,
                })
                log.info("heartbeat.operator_cycle_limit", max_cycles=max_cycles)
                self._running = False
                break
            sleep_time = max(0, self._current_interval - elapsed)

            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    async def stop(self):
        """Gracefully stop, serializing duplicate shutdown requests."""
        async with self._stop_cleanup_lock:
            await self._stop_resources()

    async def _stop_resources(self):
        log.info("heartbeat.stopping", total_cycles=self.ctx.cycle_number)
        self._running = False
        # AtlasTools owns a subprocess and asyncio streams tied to this
        # heartbeat's event loop.  Reap it before the loop closes so a later
        # mission cannot inherit stale loop-bound futures or a zombie worker.
        atlas_tools = getattr(self, "_atlas_tools", None)
        self._atlas_tools = None
        close_atlas = getattr(atlas_tools, "close", None)
        if close_atlas is not None:
            try:
                await close_atlas()
            except Exception as exc:
                log.warning("heartbeat.atlas_tools_close_failed", error=str(exc))
        # The native AMY lifecycle awaits stop inside its evidence context.
        # Reap Atlas first so the launcher can seal partial evidence without
        # racing an active training write. Never call this from inside ACT.
        callback = self._operator_stop_callback
        if callback is not None and not self._operator_stop_callback_started:
            self._operator_stop_callback_started = True
            try:
                with evidence_span("operator.session_stop_cleanup", {
                    "reason": self.stop_reason or "session_stopping",
                    "cycle": self.ctx.cycle_number,
                    "scientific_goal_verified_complete": False,
                }, actor="operator.runtime") as phase:
                    phase.result(await callback())
            except Exception as exc:
                # Cleanup failure must remain evidence, and cannot prevent
                # other resources from being flushed. Cancellation propagates.
                log.warning("heartbeat.operator_stop_cleanup_failed", error=str(exc))
        # Flush the debounced knowledge graph here too: the mission-complete
        # path reaches heartbeat.stop() but NOT amy.stop(), so without this the
        # final <save_interval window of facts would be silently dropped.
        flush = getattr(self.semantic_memory, "flush", None)
        if flush is not None:
            try:
                await flush()
            except Exception as exc:
                log.warning("heartbeat.semantic_flush_failed", error=str(exc))

    def _sync_current_goal_from_mission(self):
        """Set ctx.current_goal from the goal stack's active mission if it is
        currently empty. Safe no-op if there is no mission or it is already set."""
        if self.ctx.current_goal:
            return
        gs = getattr(self, "goal_stack", None)
        mission_id = getattr(gs, "mission_id", None) if gs else None
        if not mission_id:
            return
        mission = gs.goals.get(mission_id)
        if mission and getattr(mission, "description", ""):
            self.ctx.current_goal = mission.description

    def _rehydrate_continuation_context(self) -> None:
        """Restore bounded thought and search continuity when resuming persisted memory."""
        episodes = getattr(self.episodic_memory, "_buffer", None)
        if not isinstance(episodes, list):
            episodes = []

        if not self.ctx.thoughts and episodes:
            restored_thoughts = []
            for ep in episodes:
                if not isinstance(ep, dict) or ep.get("event_type") != "cognitive_cycle":
                    continue
                meta = ep.get("metadata") if isinstance(ep.get("metadata"), dict) else {}
                restored_thoughts.append(
                    {
                        "action_type": str(meta.get("action_type") or "think_more"),
                        "content": str(ep.get("content") or ""),
                        "cycle": int(meta.get("cycle") or 0),
                        "restored_from_prior_run": True,
                    }
                )
            self.ctx.thoughts = restored_thoughts[-8:]

        if not self._recent_queries and episodes:
            queries: list[str] = []
            for ep in episodes:
                if not isinstance(ep, dict) or ep.get("event_type") not in ("literature_search", "research"):
                    continue
                meta = ep.get("metadata") if isinstance(ep.get("metadata"), dict) else {}
                q = str(meta.get("query") or "").strip()[:100]
                if q and q not in queries:
                    queries.append(q)
            self._recent_queries = queries[-15:]

        gs = getattr(self, "goal_stack", None)
        active_subgoals = 0
        if gs is not None and isinstance(getattr(gs, "goals", None), dict):
            active_subgoals = len(
                [
                    g
                    for g in gs.goals.values()
                    if getattr(g, "depth", 0) > 0 and getattr(getattr(g, "status", None), "value", "") == "active"
                ]
            )

        receipts_count = len(getattr(self, "_experiment_receipts", {}) or {})
        if episodes or receipts_count or active_subgoals:
            record_event(
                "heartbeat.continuation_rehydrated",
                {
                    "prior_episodes": len(episodes),
                    "restored_thoughts": len(self.ctx.thoughts),
                    "restored_queries": len(self._recent_queries),
                    "inherited_receipts": receipts_count,
                    "active_subgoals": active_subgoals,
                },
            )

    async def _beat(self):
        """
        One full cognitive cycle.

        This is the "thought" of A.M.Y. Every beat she:
        1. Opens her senses
        2. Decides what to focus on
        3. Thinks about it recursively
        4. Takes action
        5. Learns from the result
        6. Checks if she found something worth reporting
        """
        with evidence_span("heartbeat.cycle", {
            "cycle": self.ctx.cycle_number, "goal": self.ctx.current_goal,
        }) as cycle_span:
            log.debug("heartbeat.beat", cycle=self.ctx.cycle_number, state=self.ctx.state.value)

            # ──────────── 1. PERCEIVE ────────────
            self.ctx.state = CognitiveState.PERCEIVING
            with evidence_span("heartbeat.perceive", {"cycle": self.ctx.cycle_number}) as phase:
                perceptions = await self._perceive()
                phase.result(perceptions)

            # ──────────── 2. ATTEND (Global Workspace) ────────────
            self.ctx.state = CognitiveState.ATTENDING
            with evidence_span("heartbeat.attend", {"perceptions": perceptions}) as phase:
                focus = await self._attend(perceptions)
                phase.result(focus)
            self.ctx.current_focus = focus.get("content", "")

            # ──────────── 3. THINK (Recursive Reasoning) ────────────
            self.ctx.state = CognitiveState.THINKING
            with evidence_span("heartbeat.think", {"focus": focus}) as phase:
                thought = await self._think(focus)
                phase.result(thought)
            if thought.get('reasoning_failure') or thought.get('error') == 'incomplete_model_response':
                self._decision_failure_streak += 1
                self._decision_failure_total += 1
            else:
                self._decision_failure_streak = 0
            failure_limit = self.config.get('max_consecutive_decision_failures', 5)
            total_limit = self.config.get('max_total_decision_failures', 30)
            if self._decision_failure_streak >= failure_limit or self._decision_failure_total >= total_limit:
                self.stop_reason = 'decision_failure_circuit_open'
                record_event('run.circuit_open', {'reason': self.stop_reason,
                    'consecutive_failures': self._decision_failure_streak,
                    'total_failures': self._decision_failure_total, 'discovery_claim': False})
                self._running = False
                cycle_span.result({'thought': thought, 'action_result': {'type': 'circuit_stop', 'success': False}})
                return

            # ──────────── 4. ACT ────────────
            if not self._running:
                # A stop arrived while this cycle was thinking: do not start new work
                # (run-03: a cell launched a fresh 900 s experiment after shutdown).
                record_event("heartbeat.act_skipped_after_stop", {"action_type": thought.get("action_type")})
                return
            self.ctx.state = CognitiveState.ACTING
            with evidence_span("heartbeat.act", {"thought": thought}) as phase:
                action_result = await self._act(thought)
                phase.result(action_result)
            # Feed failures back explicitly; an error must not disappear while
            # the next prompt contains only previous successful experiments.
            self._last_action_outcome = {key: action_result[key] for key in
                                         ("type", "tool_name", "success", "error", "assessment", "experiment_id")
                                         if isinstance(action_result, dict) and key in action_result}
            if isinstance(action_result, dict) and isinstance(action_result.get('result'), dict):
                self._last_action_outcome.update({
                    'success': action_succeeded(action_result),
                    'experiment_id': action_result['result'].get('experiment_id'),
                    'error': action_result['result'].get('stderr', '')[:1200]})
                fv = action_result['result'].get('frontier_verification')
                if isinstance(fv, list) and fv:
                    compact = []
                    for v in fv[:5]:
                        if not isinstance(v, dict):
                            continue
                        item = {k: v[k] for k in ("candidate_type", "valid", "accepted", "target", "value",
                                                   "sota_status", "witness_path", "priority_check_required") if k in v}
                        if not v.get("valid"):
                            item["errors"] = list((v.get("verification") or {}).get("errors") or [])[:3]
                        compact.append(item)
                    self._last_action_outcome['frontier_verification'] = compact
            top_fv = action_result.get('frontier_verification') if isinstance(action_result, dict) else None
            if isinstance(top_fv, list) and top_fv:
                items = []
                for v in top_fv[:5]:
                    if isinstance(v, dict):
                        item = {k: v[k] for k in ("candidate_type", "valid", "accepted", "target", "value",
                                                   "sota_status", "witness_path") if k in v}
                        if not v.get("valid"):
                            item["errors"] = list((v.get("verification") or {}).get("errors") or [])[:3]
                        items.append(item)
                self._last_action_outcome['frontier_verification'] = items
            try:
                harvested = self._harvest_workspace_frontier()
            except Exception as exc:  # a junk workspace file must never cost the cycle
                log.warning("heartbeat.harvest_failed", error=str(exc))
                harvested = []
            if harvested:
                self._last_action_outcome.setdefault('frontier_verification', [])
                self._last_action_outcome['frontier_verification'] = (
                    list(self._last_action_outcome['frontier_verification']) + harvested)[:8]
            if isinstance(action_result.get("synthesis_validation"), dict):
                self._last_action_outcome["synthesis_validation"] = {
                    key: action_result["synthesis_validation"][key]
                    for key in ("passed", "errors", "scope") if key in action_result["synthesis_validation"]}
            self.metrics.record_action(thought.get("action_type", "think_more"), action_result)
            finish_requested = (action_result.get("type") == "finish_session"
                                and action_result.get("success") is True)

            # ──────────── LOOP DETECTION ────────────
            current_action = thought.get("action_type", "think_more")
            current_key = _action_repetition_key(thought)
            if current_key == self._last_action_key:
                self._consecutive_same_action += 1
            else:
                self._consecutive_same_action = 0
            self._last_action_type = current_action
            self._last_action_key = current_key
            record_event("heartbeat.action_repetition", {
                "action_type": current_action,
                "comparison_basis": "tool_request_v1" if current_action == "run_scientific_tool" else "action_type",
                "key_sha256": current_key,
                "consecutive_repetitions": self._consecutive_same_action,
            })
            # Trigger once per unchanged-action streak. Periodic reflections
            # continue below; forcing on every later repetition amplifies
            # transport failures that fall back to the same think_more action.
            if self._consecutive_same_action == 8:
                log.warning(
                    "heartbeat.loop_detected",
                    action=current_action,
                    streak=self._consecutive_same_action,
                )
                # Force a reflection immediately
                self.ctx.cycles_since_reflection = self.config["max_cycles_before_reflection"]

            # ──────────── MISSION COMPLETION DETECTION ────────────
            self._mission_cycle_count = getattr(self, "_mission_cycle_count", 0) + 1
            content = thought.get("content", "")
            _mission_complete_phrases = (
                "MISSION COMPLETE", "MISSION STATUS: COMPLETE",
                "FINAL MISSION CLOSURE", "DEFINITIVE MISSION CLOSE",
                "FINAL MISSION ARCHIVE", "MISSION DEFINITIVELY COMPLETE",
                "SYNTHESIS COMPLETE", "DEFINITIVE SYNTHESIS",
                "FINAL SYNTHESIS", "DEFINITIVELY COMPLETE",
                "FINAL COMPREHENSIVE SYNTHESIS", "FINAL SYNTHESIS\n",
            )
            _content_lower = content.lower()
            # A rejected explicit closure must not escape its validator through
            # the legacy phrase-based mission rollover path.
            _is_mission_complete_thought = current_action != "finish_session" and (
                any(phrase in content for phrase in _mission_complete_phrases)
                or "research is complete" in _content_lower
                or "mission is complete" in _content_lower
                or "all sub-goals" in _content_lower and "complete" in _content_lower
            )

            # Check domain saturation threshold (e.g., 150 cycles) or subgoals exhausted
            max_mission_cycles = self.config.get("max_cycles_per_domain_mission", 150)
            subgoals_exhausted = False
            if hasattr(self, "goal_stack") and self.goal_stack and self._mission_cycle_count >= 20:
                active_goals = await self.goal_stack.get_current_active_goals()
                active_subgoals = [g for g in active_goals if g.get("depth", 0) > 0]
                if len(active_subgoals) == 0:
                    subgoals_exhausted = True

            cycles_saturated = self._mission_cycle_count >= max_mission_cycles

            legacy_transition_requested = (
                _is_mission_complete_thought or subgoals_exhausted or cycles_saturated
            )
            if self._require_session_synthesis_validation and legacy_transition_requested:
                # Mission heuristics are not scientific completion evidence. In
                # externally validated sessions only an accepted finish_session
                # may close the session normally. Operator limits, cancellation,
                # and failure circuits still stop it without a success claim.
                record_event("heartbeat.mission_transition_deferred", {
                    "mission_cycles": self._mission_cycle_count,
                    "cycles_saturated": cycles_saturated,
                    "subgoals_exhausted": subgoals_exhausted,
                    "completion_phrase": _is_mission_complete_thought,
                    "reason": "session_synthesis_validation_required",
                    "scientific_goal_verified_complete": False,
                })
                self._mission_complete_streak = 0
            elif legacy_transition_requested:
                if cycles_saturated or subgoals_exhausted:
                    log.info(
                        "heartbeat.domain_advancement_triggered",
                        reason="cycles_saturated" if cycles_saturated else "subgoals_exhausted",
                        mission_cycles=self._mission_cycle_count,
                    )
                    await self._advance_to_next_mission(thought, transition_reason='budget_exhausted' if cycles_saturated else 'subgoals_retired_or_exhausted')
                    self._mission_complete_streak = 0
                    self._consecutive_same_action = 0
                    self._last_action_key = None
                    self._mission_cycle_count = 0
                else:
                    self._mission_complete_streak += 1
                    log.info(
                        "heartbeat.mission_complete_signal",
                        streak=self._mission_complete_streak,
                        action=current_action,
                    )
                    if self._mission_complete_streak >= 3:
                        log.info(
                            "heartbeat.mission_complete_detected",
                            streak=self._mission_complete_streak,
                        )
                        await self._advance_to_next_mission(thought)
                        self._mission_complete_streak = 0
                        self._consecutive_same_action = 0
                        self._last_action_key = None
                        self._mission_cycle_count = 0
            elif current_action == "think_more":
                # Only reset streak on a think_more that does NOT signal completion
                self._mission_complete_streak = 0

            # ──────────── 5. LEARN ────────────
            self.ctx.state = CognitiveState.LEARNING
            with evidence_span("heartbeat.learn", {"thought": thought, "action_result": action_result}) as phase:
                await self._learn(thought, action_result)
                memory_state = {
                    "cycle": self.ctx.cycle_number, "state": "after_learning",
                    "semantic_facts": _memory_snapshot(getattr(self, "semantic_memory", None), "facts"),
                    "semantic_claims": _memory_snapshot(getattr(self, "semantic_memory", None), "claims"),
                    "world_model_beliefs": _memory_snapshot(getattr(self, "world_model", None), "beliefs"),
                    "scientific_truth_verified": False,
                }
                if self.config.get('memory_checkpoint_interval', 1) > 1:
                    record_event('memory.checkpoint', self._memory_checkpoints.encode(memory_state))
                else:
                    record_event('memory.snapshot', memory_state)
                phase.result({"completed": True})

            if finish_requested:
                # Finish the accepted action's learning/receipts before closing
                # resources. Do not trigger another mission or model reflection.
                record_event("run.session_finish", {
                    "cycle": self.ctx.cycle_number, "action_result": action_result,
                    "scientific_goal_verified_complete": False,
                }, actor="amy.heartbeat")
                await self.stop()
                cycle_span.result({"thought": thought, "action_result": action_result})
                return

            # ──────────── 6. CHECK FOR BREAKTHROUGH ────────────
            with evidence_span("heartbeat.check_breakthrough", {"thought": thought, "action_result": action_result}) as phase:
                phase.result(await self._check_breakthrough(thought, action_result))

            # ──────────── 7. MAYBE REFLECT ────────────
            self.ctx.cycles_since_reflection += 1
            if self.ctx.cycles_since_reflection >= self.config["max_cycles_before_reflection"]:
                self.ctx.state = CognitiveState.REFLECTING
                with evidence_span("heartbeat.reflect", {"cycle": self.ctx.cycle_number}) as phase:
                    phase.result(await self._reflect())
                self.ctx.cycles_since_reflection = 0

            # ──────────── ADAPT HEARTBEAT RATE ────────────
            self._adapt_interval()
            cycle_span.result({"thought": thought, "action_result": action_result})

    async def _perceive(self) -> list[dict]:
        """
        Sample all senses. What's happening in the world right now?
        Unlike a traditional AI that only perceives when prompted,
        A.M.Y continuously samples her environment.
        """
        perceptions = []

        # Time perception — always active
        time_data = await self.time_sensor.sense()
        perceptions.append({"source": "time", "data": time_data})

        # Current goal context
        current_goals = await self.goal_stack.get_active_goals()
        perceptions.append({"source": "goals", "data": current_goals})

        # World model predictions vs reality (surprise detection)
        surprise = await self.world_model.compute_surprise(perceptions)
        self.ctx.surprise_level = surprise
        perceptions.append({"source": "surprise", "data": {"level": surprise}})

        # Curiosity signal — what does A.M.Y *want* to know?
        curiosity_signal = await self.curiosity.get_signal(
            world_model=self.world_model,
            goal_stack=self.goal_stack,
        )
        perceptions.append({"source": "curiosity", "data": curiosity_signal})

        return perceptions

    async def _attend(self, perceptions: list[dict]) -> dict:
        """
        Global Workspace: multiple modules compete for the spotlight.
        Only one "thought" gets broadcast to all other modules.
        """
        candidates = []

        # Goal-directed attention: what does the current goal need?
        goal_candidate = await self.goal_stack.get_attention_candidate()
        if goal_candidate:
            candidates.append({
                "content": goal_candidate["description"],
                "goal_id": goal_candidate["id"],
                "source": "goal_stack",
                "priority": goal_candidate.get("priority", 0.5),
                "type": "goal_directed",
            })

        # Curiosity-driven attention: what is surprising/novel?
        if self.ctx.surprise_level > self.curiosity.config.get("surprise_threshold", 0.7):
            candidates.append({
                "content": f"High surprise detected: {self.ctx.surprise_level:.2f}",
                "source": "curiosity",
                "priority": self.ctx.surprise_level,
                "type": "curiosity_driven",
            })

        # Memory-driven: does something from the past connect to now?
        memory_candidate = await self.episodic_memory.get_recent_relevant(
            context=self.ctx.current_goal
        )
        if memory_candidate:
            candidates.append({
                "content": memory_candidate.get("content", ""),
                "source": "episodic_memory",
                "priority": memory_candidate.get("relevance", 0.3),
                "type": "memory_driven",
            })

        # Let the Global Workspace decide
        winner = await self.workspace.compete_and_broadcast(candidates)

        log.debug(
            "heartbeat.attention",
            focus=winner.get("content", "")[:100],
            source=winner.get("source", ""),
        )
        return winner

    async def _think(self, focus: dict) -> dict:
        """
        Recursive reasoning about the focused content.
        Can spawn sub-thoughts, like SOAR's universal subgoaling.
        """
        # Use the same current-mission filter as goal-directed attention.
        active_goals = await self.goal_stack.get_current_active_goals()
        pending = [g for g in active_goals if g.get("depth", 0) > 0]
        focused = [g for g in pending if g.get("id") == focus.get("goal_id")]
        others = [g for g in pending if g not in focused]
        # Keep the actual focus visible and rotate the remaining bounded window.
        # Entries outside this prompt remain active in the goal stack.
        offset = (max(self.ctx.cycle_number, 1) - 1) % len(others) if others else 0
        rotated = others[offset:] + others[:offset]
        visible = (focused + rotated)[:5]
        sub_goals = [g.get("description", "") for g in visible]

        # Meta-review feedback: recurring weaknesses synthesized from prior
        # paper reviews, fed into the prompt so later cycles pre-empt repeated
        # mistakes (the Co-Scientist "learning without backprop" loop). Empty
        # until enough recurring signal has accumulated.
        meta_feedback = ""
        if self.self_retrain is not None:
            try:
                meta_feedback = self.self_retrain.feedback_prompt_suffix()
            except Exception as exc:
                log.warning("heartbeat.meta_feedback_failed", error=str(exc))

        from core.experiment_context import receipt_context

        index = getattr(self, "_experiment_receipts", {})
        profile = self.config.get("experiment_receipt_projection", "legacy")
        if profile == "ssh_outward_decimal_v1":
            from core.ssh_receipt_projection import projected_receipt_context
            index_context = projected_receipt_context(index)
            record_event("memory.receipt_context_projected", {
                "profile": profile,
                "prompt_index_enabled": getattr(self.reasoning, "config", {}).get("experiment_receipt_context", True),
                "original_index_encoding": "ordered_key_value_pairs",
                "original_index": record_bytes("receipt-index-original", canonical(list(index.items())), "application/json"),
                "projected_context": record_bytes("receipt-index-projected", canonical(index_context), "application/json"),
                "total_receipts": len(index),
                "visible_receipts": len(index_context["visible_receipts"]),
                "omitted_receipts": index_context["omitted_receipts"],
                "projection_fallback_ids": [r["experiment_id"] for r in index_context["visible_receipts"]
                                            if r.get("projection_status", {}).get("status") == "fallback_original"],
                "interpretation_verified": False,
            })
        else:
            index_context = receipt_context(index)

        catalog = {}
        if getattr(self.reasoning, "config", {}).get("experiment_execution_catalog", False):
            from core.execution_catalog import execution_catalog
            catalog = execution_catalog(index)
            record_event("memory.execution_catalog", catalog)

        pivot_cycles = int(self.config.get("stagnation_pivot_cycles", 6))
        stagnation_warning = None
        failing_tools = {k: v for k, v in getattr(self, "_consecutive_tool_failures", {}).items() if v >= 3}
        if failing_tools:
            stagnation_warning = {
                "reason": f"Repeated tool failures detected: {failing_tools}",
                "instruction": "Pause calling the failing tool repeatedly; validate formulation in fast Python first or switch strategy.",
            }
        elif getattr(self, "_cycles_without_verified_gain", 0) >= pivot_cycles:
            stagnation_warning = {
                "reason": f"{self._cycles_without_verified_gain} cycles elapsed without verified frontier gain or new certificate",
                "instruction": "Change representation, neighborhood, symmetry subgroup, or search formulation immediately; do NOT rerun identical local loops.",
            }

        tool_schemas = await self._get_scientific_tool_schemas()
        thought = await self.reasoning.reason(
            focus=focus,
            context={
                "current_goal": self.ctx.current_goal,
                "operating_contract": self._operating_contract,
                "allowed_actions": self.config.get("allowed_actions"),
                "allowed_scientific_tools": self.config.get("allowed_scientific_tools"),
                **({"scientific_tool_schemas": tool_schemas} if tool_schemas else {}),
                "frontier_board": self._frontier_board.summary_for_prompt() if getattr(self, "_frontier_board", None) else None,
                "stagnation_warning": stagnation_warning,
                "cycle": self.ctx.cycle_number,
                "recent_thoughts": self.ctx.thoughts[-5:],
                "recent_queries": self._recent_queries[-15:],
                "recent_hypotheses": list(self._recent_hypotheses)[-8:],
                "consecutive_same_action": self._consecutive_same_action,
                "last_action_type": self._last_action_type,
                "action_repetition_basis": "tool_request_v1" if self._last_action_type == "run_scientific_tool" else "action_type",
                "active_sub_goals": sub_goals,
                "active_sub_goal_count": len(pending),
                "active_sub_goal_window": {
                    "visible_ids": [g.get("id") for g in visible],
                    "omitted_count": len(pending) - len(visible),
                    "offset": offset,
                },
                "meta_review_feedback": meta_feedback,
                "recent_tool_results": list(getattr(self, "_tool_results_history", ()) or ())[-3:],
                "experiment_receipt_index": index_context,
                "experiment_execution_catalog": catalog,
                "last_action_outcome": getattr(self, "_last_action_outcome", {}),
                "runtime_budget": {"max_cycles": self.config.get("max_cycles"),
                                   "current_cycle": self.ctx.cycle_number},
            },
            world_model=self.world_model,
            semantic_memory=self.semantic_memory,
            skill_library=self.skill_library,
        )

        # Record the thought in the stream of consciousness
        self.ctx.thoughts.append(thought)
        if len(self.ctx.thoughts) > 100:
            self.ctx.thoughts = self.ctx.thoughts[-50:]

        return thought

    async def _act(self, thought: dict) -> dict:
        """
        Turn thought into action. This could be:
        - Research: search for papers, read articles
        - Experiment: write and run Python code in sandbox
        - Run script: write and run bash scripts for data processing, file ops
        - Write paper: synthesize findings into a structured academic PDF paper
        - Peer review paper: send hypothesis to Atlas for full scientific validation + peer review
        - Decompose: break a goal into sub-goals
        - Create: write a new skill/tool
        - Nothing: sometimes the best action is to keep thinking
        """
        action_type = thought.get("action_type", "think_more")
        config = getattr(self, "config", {})
        allowed = config.get("allowed_actions") if isinstance(config, dict) else None
        if allowed is not None and action_type not in allowed:
            result = {"type": action_type, "success": False, "error": "action_outside_operator_allowlist",
                      "requested_action": action_type, "allowed_actions": allowed}
            record_event("operator.action_blocked", result)
            return result
        if action_type == "finish_session" and (allowed is None or "finish_session" not in allowed):
            return {"type": action_type, "success": False, "error": "session_finish_not_enabled"}
        blocked = self._safety_block_for_thought(action_type, thought)
        if blocked:
            return blocked

        if action_type == "research":
            return await self._act_research(thought)
        elif action_type == "search_literature":
            return await self._act_search_literature(thought)
        elif action_type == "experiment":
            return await self._act_experiment(thought)
        elif action_type == "run_script":
            return await self._act_run_script(thought)
        elif action_type == "write_paper":
            return await self._act_write_paper(thought)
        elif action_type == "peer_review_paper":
            return await self._act_peer_review_paper(thought)
        elif action_type == "run_scientific_tool":
            return await self._act_run_scientific_tool(thought)
        elif action_type == "decompose_goal":
            return await self._act_decompose(thought)
        elif action_type == "create_skill":
            return await self._act_create_skill(thought)
        elif action_type == "think_more":
            # Recursive thinking — go deeper
            return {"type": "think_more", "depth": thought.get("depth", 0) + 1}
        elif action_type == "finish_session":
            summary = thought.get("session_summary")
            fields = {"reason", "experiment_ids", "unresolved", "next_steps"}
            if (not isinstance(summary, dict) or set(summary) != fields
                    or not isinstance(summary["reason"], str) or not summary["reason"].strip()
                    or not isinstance(thought.get("content"), str) or not thought["content"].strip()
                    or any(not isinstance(summary[key], list)
                           or any(not isinstance(item, str) or not item.strip() for item in summary[key])
                           for key in ("experiment_ids", "unresolved", "next_steps"))):
                return {"type": action_type, "success": False, "error": "invalid_session_summary",
                        "required": "content and session_summary with reason, experiment_ids, unresolved, next_steps"}
            known = getattr(self, "_experiment_receipts", {})
            if any(identifier not in known for identifier in summary["experiment_ids"]):
                return {"type": action_type, "success": False, "error": "unknown_session_experiment_id"}
            validation = None
            if self._require_session_synthesis_validation:
                from core.session_synthesis import check_session_synthesis
                validation = check_session_synthesis(
                    self._session_synthesis_validator, thought, list(self._tool_results_history))
                if validation["passed"] is not True:
                    return {"type": action_type, "success": False,
                            "error": "session_synthesis_rejected", "synthesis_validation": validation,
                            "scientific_goal_verified_complete": False}
            return {"type": action_type, "success": True, "scope": "current_heartbeat_session_only",
                    "summary": json.loads(json.dumps(summary, allow_nan=False)), "content": thought["content"],
                    "interpretation_verified": False, "scientific_goal_verified_complete": False,
                    **({"synthesis_validation": validation} if validation is not None else {})}
        else:
            return {"type": "noop"}

    def _safety_block_for_thought(self, action_type: str, thought: dict) -> dict | None:
        """Fail-closed anti-abuse check before A.M.Y executes side-effecting actions."""
        try:
            from core.safety_kernel import blocked_message, evaluate_safety

            action_details = _action_details(thought)
            content = json.dumps(
                {
                    "content": thought.get("content", ""),
                    "hypothesis": thought.get("hypothesis", action_details.get("hypothesis", "")),
                    "research_query": thought.get("research_query", action_details.get("research_query", "")),
                    "script": thought.get("script", action_details.get("script", "")),
                    "code": thought.get("code", action_details.get("code", "")),
                    "purpose": thought.get("purpose", action_details.get("purpose", "")),
                    "paper_topic": thought.get("paper_topic", action_details.get("paper_topic", "")),
                    "tool_name": thought.get("tool_name", action_details.get("tool_name", "")),
                    "tool_input": thought.get("tool_input", action_details.get("tool_input", "")),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            decision = evaluate_safety(
                operation=f"heartbeat.{action_type}",
                content=content,
                domain=thought.get("domain", action_details.get("domain", "")),
                tool_name=thought.get("tool_name", action_details.get("tool_name", "")),
            )
        except Exception as exc:
            return {
                "type": action_type,
                "success": False,
                "error": "Blocked by safety policy",
                "reason": f"safety kernel unavailable: {exc}",
            }

        if decision.allowed:
            return None

        log.warning(
            "heartbeat.safety_blocked",
            action_type=action_type,
            rules=decision.matched_rules,
        )
        return {
            "type": action_type,
            "success": False,
            "error": "Blocked by safety policy",
            "message": blocked_message(decision),
            "safety_decision": decision.to_dict(),
        }

    async def _act_research(self, thought: dict) -> dict:
        """Search the web/papers for information related to the current thought."""
        query = thought.get("research_query", thought.get("content", ""))
        results = await self.web_sensor.search(query)

        # Log query to avoid repetition
        self._recent_queries.append(query[:100])
        if len(self._recent_queries) > 20:
            self._recent_queries = self._recent_queries[-20:]

        if results:
            await self.episodic_memory.record(
                event_type="research",
                content=f"Searched: {query}",
                metadata={"results_count": len(results), "query": query},
            )
            # Feed results into world model
            await self.world_model.update_with_observations(results)

        return {"type": "research", "query": query, "results": results}

    async def _act_search_literature(self, thought: dict) -> dict:
        """Búsqueda de literatura científica real usando Atlas (arXiv, PubMed, Semantic Scholar)."""
        limit = self.config.get("max_literature_searches")
        if limit is not None and self._literature_search_count >= limit:
            result = {"type": "search_literature", "success": False,
                      "error": "operator_literature_search_limit_reached",
                      "searches_completed": self._literature_search_count,
                      "max_literature_searches": limit,
                      "scientific_truth_verified": False}
            record_event("operator.literature_search_blocked", result)
            return result
        self._literature_search_count += 1
        from core.atlas_tools import get_atlas_tools
        if self._atlas_tools is None:
            self._atlas_tools = get_atlas_tools()

        query = str(thought.get("research_query", thought.get("hypothesis", thought.get("content", ""))))
        domain = thought.get("domain", "medicine")
        self._recent_queries.append(str(query)[:100])
        if len(self._recent_queries) > 20:
            self._recent_queries = self._recent_queries[-20:]

        log.info("heartbeat.atlas_literature_search", query=query[:80], domain=domain)
        result = await self._atlas_tools.search_literature(query, domain=domain)

        receipt_id = None
        receipt_path = os.getenv("AMY_ML_LITERATURE_RECEIPTS")
        if receipt_path:
            receipt = {"schema": "amy.literature_receipt.v1", "sequence": self._literature_search_count,
                       "query": query, "domain": domain, "result": result}
            receipt_id = "literature-" + hashlib.sha256(canonical(receipt)).hexdigest()[:16]
            receipt["id"] = receipt_id
            path = Path(receipt_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(receipt, sort_keys=True, separators=(",", ":"), default=str) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            record_event("operator.literature_receipt", {"id": receipt_id, "path": str(path),
                                                         "sequence": self._literature_search_count})

        papers = result.get("papers", result.get("sources", {}).get("papers", []))
        support = result.get("support_score", 0)

        # Feed real papers into world model
        if papers:
            obs = [
                {
                    "title": p.get("title", "") if isinstance(p, dict) else str(p),
                    "content": p.get("abstract", p.get("summary", "")) if isinstance(p, dict) else "",
                }
                for p in papers[:6]
            ]
            await self.world_model.update_with_observations(obs)

        await self.episodic_memory.record(
            event_type="literature_search",
            content=f"Literature: {query[:80]} | support={support:.2f} | papers={len(papers)}",
            metadata={"query": query, "domain": domain, "support_score": support, "papers_found": len(papers),
                      "literature_result": result, "scientific_truth_verified": False},
        )
        log.info("heartbeat.atlas_literature_done", papers=len(papers), support=round(support, 2))
        # Keep provider coverage and failures alongside hits: an empty or
        # partial search must remain distinguishable from negative evidence.
        # Retrieval relevance/support is not verification of scientific truth.
        # Put the binding fields first: bounded observation projections keep
        # the beginning of this object when paper metadata is very large.
        return {"type": "search_literature", "literature_receipt_id": receipt_id,
                "query": query, **result,
                "searches_completed": self._literature_search_count,
                "max_literature_searches": limit,
                "papers": papers, "support_score": support, "scientific_truth_verified": False}

    async def _act_experiment(self, thought: dict) -> dict:
        """Write and execute code to test a hypothesis."""
        blocked = self._safety_block_for_thought("experiment", thought)
        if blocked:
            return blocked
        hypothesis = thought.get("hypothesis", "")
        code = thought.get("code", "")

        if not code:
            # Ask reasoning engine to generate experimental code
            code = await self.reasoning.generate_experiment_code(
                hypothesis=hypothesis,
                available_skills=await self.skill_library.list_skills(),
            )

        # Execute in sandbox via CodeExperimentSkill for provenance tracking
        from skills.code_experiment import CodeExperimentSkill
        skill = CodeExperimentSkill(self._sandbox_config())
        result = await skill.run_experiment(hypothesis=hypothesis, code=code, language="python")

        await self.episodic_memory.record(
            event_type="experiment",
            content=f"Hypothesis: {hypothesis}",
            metadata={"code": code, "result": result},
        )

        receipt = sandbox_receipt(result, code, action_type='experiment')
        self._receipt_store.add(receipt)
        if getattr(self, "_frontier_board", None) is not None and (
                result.get("success") is True or result.get("result_files")):
            self._publish_frontier_from_experiment(result, receipt["experiment_id"])
        return {"type": "experiment", "hypothesis": hypothesis, "result": result}

    def _publish_frontier_from_experiment(self, result: dict, experiment_id: str) -> None:
        """Independently verify candidate witnesses / gadgets before updating the shared FrontierBoard."""
        board = getattr(self, "_frontier_board", None)
        if board is None:
            return
        cell_id = str(self.config.get("cell_id", "agent"))
        stdout = str(result.get("stdout") or "")
        result_files = result.get("result_files") or {}

        dead_end_payloads: list[dict] = []
        if isinstance(result_files.get("frontier_dead_end.json"), str):
            try:
                obj = json.loads(result_files["frontier_dead_end.json"])
                if isinstance(obj, list):
                    dead_end_payloads.extend(x for x in obj if isinstance(x, dict))
                elif isinstance(obj, dict):
                    dead_end_payloads.append(obj)
            except Exception:
                pass
        for line in stdout.splitlines():
            if line.startswith("FRONTIER_DEAD_END_JSON:"):
                try:
                    obj = json.loads(line.split(":", 1)[1].strip())
                    if isinstance(obj, dict):
                        dead_end_payloads.append(obj)
                except Exception:
                    pass
        if len(dead_end_payloads) > 20:
            record_event("frontier.dead_ends_truncated", {"cell": cell_id, "received": len(dead_end_payloads), "kept": 20})
            dead_end_payloads = dead_end_payloads[:20]
        for item in dead_end_payloads:
            board.record_dead_end(
                family=str(item.get("family", "")),
                reason=str(item.get("reason", "")),
                cell=cell_id,
                experiment_id=experiment_id,
            )
            record_event("frontier.dead_end_recorded", {"cell": cell_id, "experiment_id": experiment_id, **item})

        cand_payloads: list[dict] = []
        if isinstance(result_files.get("frontier_candidate.json"), str):
            try:
                obj = json.loads(result_files["frontier_candidate.json"])
                if isinstance(obj, list):
                    cand_payloads.extend(x for x in obj if isinstance(x, dict))
                elif isinstance(obj, dict):
                    cand_payloads.append(obj)
            except Exception:
                pass
        for line in stdout.splitlines():
            if line.startswith("FRONTIER_CANDIDATE_JSON:"):
                try:
                    obj = json.loads(line.split(":", 1)[1].strip())
                    if isinstance(obj, dict):
                        cand_payloads.append(obj)
                except Exception:
                    pass

        if not cand_payloads:
            return

        from core.sota_seeds.shannon_c7_sota import verify_c7_independent_set, verify_yu_gao_gadget
        try:
            from core.sota_seeds.open_math_frontier import OPEN_MATH_VERIFIERS
        except Exception as exc:  # the C_7 path must keep working without the open-math module
            OPEN_MATH_VERIFIERS = {}
            log.warning("heartbeat.open_math_verifiers_unavailable", error=str(exc))
        verdicts = []
        for payload in cand_payloads[:20]:
          try:
            ctype = payload.get("candidate_type")
            if isinstance(ctype, str) and ctype in OPEN_MATH_VERIFIERS:
                verdicts.append(self._publish_open_math_candidate(board, payload, cell_id, experiment_id))
                continue
            if ctype == "c7_independent_set":
                dim = int(payload.get("dim", 5))
                v = verify_c7_independent_set(payload.get("vertices"), dim)
                if not v.get("valid"):
                    verdict = {"candidate_type": ctype, "accepted": False, "valid": False, "verification": v}
                    record_event("frontier.candidate_rejected", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
                    verdicts.append(verdict)
                    continue
                pub = board.record_verified_result(
                    target=f"C_7^{dim}",
                    value=v["size"],
                    kind="lower_bound",
                    cell=cell_id,
                    experiment_id=experiment_id,
                    verifier="host_c7_independent_verifier",
                    verified_independently=True,
                    witness_sha256=v["sha256"],
                    rate=v["rate"],
                    parent_rate=payload.get("parent_rate"),
                    notes=str(payload.get("notes", ""))[:200],
                )
                verdict = {"candidate_type": ctype, "valid": True, "size": v["size"], "dim": dim, **pub}
                record_event("frontier.candidate_verified", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
                verdicts.append(verdict)
            elif ctype == "yu_gao_gadget":
                dim = int(payload.get("dim", 5))
                v = verify_yu_gao_gadget(
                    payload.get("I"),
                    payload.get("pairs"),
                    payload.get("PH"),
                    payload.get("PV"),
                    payload.get("X"),
                    dim=dim,
                )
                if not v.get("valid"):
                    verdict = {"candidate_type": ctype, "accepted": False, "valid": False, "verification": v}
                    record_event("frontier.candidate_rejected", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
                    verdicts.append(verdict)
                    continue
                pub = board.record_verified_result(
                    target="capacity_rate",
                    value=v["best_rate"],
                    kind="lower_bound",
                    cell=cell_id,
                    experiment_id=experiment_id,
                    verifier="host_yu_gao_gadget_verifier",
                    verified_independently=True,
                    witness_sha256=v["sha256"],
                    rate=v["best_rate"],
                    notes=f"params={v['params']} best_k={v['best_k']}",
                )
                verdict = {"candidate_type": ctype, "valid": True, "params": v["params"], "best_k": v["best_k"], "best_rate": v["best_rate"], **pub}
                record_event("frontier.candidate_verified", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
                verdicts.append(verdict)
            else:
                verdict = {"candidate_type": str(ctype)[:80], "accepted": False, "valid": False,
                           "verification": {"errors": [f"unknown candidate_type {str(ctype)[:80]!r}"]}}
                record_event("frontier.candidate_rejected", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
                verdicts.append(verdict)
          except Exception as exc:  # one malformed payload must not abort the others or the cycle
            verdict = {"candidate_type": str(payload.get("candidate_type") if isinstance(payload, dict) else None)[:80],
                       "accepted": False, "valid": False, "verification": {"errors": [f"verifier error: {exc}"]}}
            record_event("frontier.candidate_rejected", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
            verdicts.append(verdict)
        if verdicts:
            result["frontier_verification"] = verdicts

    def _harvest_workspace_frontier(self) -> list[dict]:
        """Verify frontier_candidate*/frontier_dead_end* files left in the workspace or cell root.

        Models often write these files by absolute path into their persistent workspace instead of
        the experiment's temporary cwd (run-03: two SOTA-matching witnesses were never seen by the
        host). Every new or changed file is hashed into the evidence chain and verified; background
        job files are fingerprinted so later edits are detectable.
        """
        board = getattr(self, "_frontier_board", None)
        if board is None:
            return []
        from pathlib import Path
        import hashlib as _hashlib
        cell_id = str(self.config.get("cell_id", "agent"))
        seen = getattr(self, "_harvest_seen", None)
        if seen is None:
            seen = self._harvest_seen = {}
        roots = [Path.cwd()]
        ws = self.config.get("workspace_dir")
        if ws:
            roots.append(Path(ws))
        verdicts: list[dict] = []
        for root in roots:
            try:
                files = sorted(p for p in root.iterdir() if not p.is_symlink() and p.is_file() and p.suffix == ".json" and (
                    p.name.startswith("frontier_candidate") or p.name.startswith("frontier_dead_end")))
            except OSError:
                continue
            for p in files:
                try:
                    cap = 524_288 if p.name.startswith("frontier_dead_end") else 8_388_608
                    if p.stat().st_size > cap:
                        continue
                    data = p.read_bytes()
                except OSError:
                    continue
                digest = _hashlib.sha256(data).hexdigest()
                if seen.get(str(p)) == digest:
                    continue
                seen[str(p)] = digest
                record_bytes(f"harvest:{p.name}", data, "application/json")
                record_event("frontier.workspace_file_harvested", {"cell": cell_id, "path": str(p), "sha256": digest})
                key = "frontier_dead_end.json" if p.name.startswith("frontier_dead_end") else "frontier_candidate.json"
                fake = {"stdout": "", "result_files": {key: data.decode("utf-8", errors="ignore")}}
                self._publish_frontier_from_experiment(fake, f"harvest:{p.name}:{digest[:12]}")
                verdicts.extend(v for v in fake.get("frontier_verification", []) if isinstance(v, dict))
        # fingerprint background-job files so they are covered by the evidence chain
        if ws:
            jobs = Path(ws) / "jobs"
            if jobs.is_dir():
                snap = {}
                try:
                    job_dirs = sorted(jobs.iterdir())
                except OSError:
                    job_dirs = []
                for jd in job_dirs:
                    if jd.is_symlink() or not jd.is_dir():
                        continue
                    try:
                        entries = sorted(jd.iterdir())
                    except OSError:
                        continue
                    for f in entries:
                        try:
                            if not f.is_symlink() and f.is_file() and f.stat().st_size <= 64 * 1024 * 1024:
                                snap[f"{jd.name}/{f.name}"] = _hashlib.sha256(f.read_bytes()).hexdigest()
                        except OSError:
                            pass
                fp = _hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest()
                if snap and getattr(self, "_jobs_fingerprint", None) != fp:
                    self._jobs_fingerprint = fp
                    record_event("workspace.jobs_snapshot", {"cell": cell_id, "files": snap})
        compact = []
        for v in verdicts[:5]:
            item = {k: v[k] for k in ("candidate_type", "valid", "accepted", "target", "value", "sota_status",
                                       "witness_path", "priority_check_required") if k in v}
            if not v.get("valid"):
                item["errors"] = list((v.get("verification") or {}).get("errors") or [])[:3]
            item["source"] = "workspace_harvest"
            compact.append(item)
        return compact

    def _publish_open_math_candidate(self, board, payload: dict, cell_id: str, experiment_id: str) -> dict:
        """Verify an open-math witness on the host, save it, and offer it to the FrontierBoard."""
        from pathlib import Path
        from core.sota_seeds.open_math_frontier import verify_open_math_candidate
        ctype = payload.get("candidate_type")
        v = verify_open_math_candidate(payload)
        if not v.get("valid"):
            verdict = {"candidate_type": ctype, "accepted": False, "valid": False,
                       "verification": {"errors": list(v.get("errors") or [])[:5]}}
            record_event("frontier.candidate_rejected", {"cell": cell_id, "experiment_id": experiment_id, **verdict})
            return verdict
        witness_dir = Path(board.path).parent / "witnesses"
        witness_dir.mkdir(parents=True, exist_ok=True)
        safe_target = "".join(ch if ch.isalnum() else "_" for ch in str(v["target"]))
        witness_path = witness_dir / f"{safe_target}__v{v['value']}__{v['sha256'][:12]}.json"
        if not witness_path.exists():
            tmp_path = witness_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps({
                "candidate_type": ctype, "target": v["target"], "kind": v["kind"], "value": v["value"],
                "statement": v.get("statement"), "sha256": v["sha256"], "cell": cell_id,
                "experiment_id": experiment_id, "verifier": "host_open_math_verifier",
                "witness": v.get("witness"),
            }, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp_path.replace(witness_path)
        pub = board.record_verified_result(
            target=v["target"], value=v["value"], kind=v["kind"], cell=cell_id, experiment_id=experiment_id,
            verifier="host_open_math_verifier", verified_independently=True, witness_sha256=v["sha256"],
            notes=f"witness={witness_path}",
        )
        verdict = {"candidate_type": ctype, "valid": True, "target": v["target"], "value": v["value"],
                   "statement": v.get("statement"), "witness_path": str(witness_path),
                   "priority_check_required": pub.get("sota_status") == "NEW_SOTA_ADVANCE", **pub}
        record_event("frontier.candidate_verified", {"cell": cell_id, "experiment_id": experiment_id,
                                                     **{k: val for k, val in verdict.items() if k != "record"}})
        return verdict

    async def _act_decompose(self, thought: dict) -> dict:
        """Break a complex goal into sub-goals."""
        sub_goals = thought.get("sub_goals", [])
        for sg in sub_goals:
            await self.goal_stack.push_subgoal(
                parent=self.ctx.current_goal,
                description=sg,
            )
        return {"type": "decompose", "sub_goals": sub_goals}

    async def _act_create_skill(self, thought: dict) -> dict:
        """Create a new reusable skill and save it to the library."""
        skill = thought.get("skill", {})
        await self.skill_library.register_skill(
            name=skill.get("name", "unnamed"),
            description=skill.get("description", ""),
            code=skill.get("code", ""),
        )
        return {"type": "create_skill", "skill_name": skill.get("name")}

    async def _act_run_script(self, thought: dict) -> dict:
        """Write and run a bash script for data processing or file operations."""
        blocked = self._safety_block_for_thought("run_script", thought)
        if blocked:
            return blocked
        script = thought.get("script", "")
        purpose = thought.get("purpose", "")
        language = thought.get("language", "bash")

        if not script:
            log.warning("heartbeat.run_script_empty")
            return {"type": "run_script", "success": False, "error": "no script provided"}

        from sandbox.executor import SandboxExecutor
        executor = SandboxExecutor(self._sandbox_config())
        result = await executor.execute(script, language=language)

        log.info(
            "heartbeat.script_executed",
            purpose=purpose[:80],
            success=result["success"],
            lines=len(result.get("stdout", "").splitlines()),
        )

        await self.episodic_memory.record(
            event_type="script_execution",
            content=f"Script: {purpose}",
            metadata={
                "script": script[:500],
                "success": result["success"],
                "stdout": result.get("stdout", "")[:500],
                "stderr": result.get("stderr", "")[:300],
            },
        )

        # Feed stdout into world model as an observation if successful
        if result["success"] and result.get("stdout"):
            await self.world_model.update_with_observations(
                [{"title": f"Script result: {purpose}", "content": result["stdout"][:2000]}]
            )

        receipt = sandbox_receipt(result, script, action_type='script')
        result['experiment_id'] = receipt['experiment_id']
        self._receipt_store.add(receipt)
        return {"type": "run_script", "purpose": purpose, "result": result}

    async def _act_write_paper(self, thought: dict) -> dict:
        """Synthesize current findings into a structured academic paper (PDF + Markdown).
        
        Integrates Atlas scientific tool results as computational evidence sections.
        """
        blocked = self._safety_block_for_thought("write_paper", thought)
        if blocked:
            return blocked
        from communication.paper_generator import PaperGenerator

        action_details = _action_details(thought)
        topic = thought.get("paper_topic", action_details.get("paper_topic", self.ctx.current_goal))
        log.info("heartbeat.writing_paper", topic=topic[:80])

        # Gather knowledge context
        facts = [
            _belief_to_research_fact(b)
            for b in list(self.world_model.beliefs.values())[:30]
        ]

        recent_thoughts = [
            t.get("content", "")[:200]
            for t in self.ctx.thoughts[-10:]
            if isinstance(t, dict)
        ]

        breakthrough = thought.get("breakthrough_content", "")
        if not breakthrough and self.ctx.thoughts:
            last = self.ctx.thoughts[-1]
            if isinstance(last, dict):
                breakthrough = last.get("content", "")[:800]

        # ── INTEGRACIÓN: Resultados de herramientas Atlas ─────────────────────
        # Recuperar resultados de herramientas científicas ejecutadas recientemente
        tool_results = list(getattr(self, "_tool_results_history", []))
        tool_sections = []
        experiment_ids = []
        
        if tool_results:
            tool_content_lines = [
                "This study employed computational verification through the AXIOM Atlas scientific platform. "
                "The following tool outputs were recorded; failed executions do not validate claims:",
                "",
            ]
            for tr in tool_results[-10:]:  # Last 10 tool executions
                tool_name = tr.get("tool_name", "unknown")
                tool_input = tr.get("input", "")
                result = tr.get("result", "")
                domain = tr.get("domain", "")
                
                # Format result for paper
                result_str = str(result)[:300] if result else "No output"
                tool_content_lines.append(f"**{tool_name}** (domain: {domain}):")
                tool_content_lines.append(f"- Input: `{tool_input}`")
                tool_content_lines.append(f"- Execution success: {tr.get('success', 'not recorded')}")
                tool_content_lines.append(f"- Result: {result_str}")
                tool_content_lines.append("")
                
                exp_id = tr.get("experiment_id")
                if exp_id:
                    experiment_ids.append(exp_id)
            
            tool_sections.append({
                "heading": "Computational Verification",
                "content": "\n".join(tool_content_lines),
            })
        # ─────────────────────────────────────────────────────────────────────

        # ── INTEGRACIÓN: Literatura real de Atlas ────────────────────────────
        # Buscar papers reales sobre el tema para usarlos como referencias
        literature_papers = []
        try:
            from core.atlas_tools import get_atlas_tools
            if self._atlas_tools is None:
                self._atlas_tools = get_atlas_tools()
            
            # Detectar dominio del topic
            domain_keywords = {
                "mathematics": ["prime", "number", "theorem", "conjecture", "equation", "algebra"],
                "physics": ["quantum", "energy", "rydberg", "hydrogen", "atom", "spectrum"],
                "chemistry": ["molecular", "bond", "weight", "organic", "compound", "hückel"],
                "biology": ["dna", "protein", "sequence", "gene", "amino", "bioinformatics"],
                "statistics": ["distribution", "correlation", "normal", "test", "variance"],
                "astronomy": ["star", "stellar", "exoplanet", "galaxy", "spectral", "cosm"],
                "medicine": ["clinical", "drug", "therapy", "disease", "protein", "vaccine"],
                "neuroscience": ["neural", "brain", "synaptic", "neuron", "plasticity"],
                "climate": ["climate", "temperature", "global", "co2", "atmospheric"],
                "engineering": ["manufacturing", "3d", "printing", "structural", "finite"],
            }
            topic_lower = topic.lower()
            domain = "mathematics"
            for d, kws in domain_keywords.items():
                if any(kw in topic_lower for kw in kws):
                    domain = d
                    break
            
            # Ejecutar búsqueda de literatura real
            lit_result = await self._atlas_tools.search_literature(topic, domain=domain)
            papers_raw = lit_result.get("papers", lit_result.get("sources", {}).get("papers", []))
            if not papers_raw:
                # Fallback: usar literature_search del worker
                pass
            
            if papers_raw:
                # ``search_literature`` already applies a conservative
                # domain/topic relevance gate.  Keep that audit metadata and
                # never refill the six slots with results it discarded.
                for p in papers_raw[:6]:
                    if isinstance(p, dict):
                        literature_papers.append(p)
                    elif isinstance(p, str):
                        literature_papers.append({"title": p, "authors": "", "year": ""})
        except Exception as e:
            log.warning("heartbeat.literature_search_for_paper_failed", error=str(e))
        # ─────────────────────────────────────────────────────────────────────

        generator = PaperGenerator(reasoning_engine=self.reasoning)
        result = await generator.generate_from_llm(
            topic=topic,
            knowledge_facts=facts,
            recent_thoughts=recent_thoughts,
            breakthrough_content=breakthrough,
            tool_sections=tool_sections,
            experiment_ids=experiment_ids,
            literature_papers=literature_papers,
        )

        if "error" not in result:
            log.info(
                "heartbeat.paper_written",
                title=result.get("title", ""),
                pdf=result.get("pdf_path", ""),
                words=result.get("word_count", 0),
            )
            await self.episodic_memory.record(
                event_type="paper_written",
                content=f"Paper: {result.get('title','')}",
                metadata={
                    "markdown_path": result.get("markdown_path"),
                    "pdf_path": result.get("pdf_path"),
                    "word_count": result.get("word_count", 0),
                    "tools_used": [t.get("tool_name") for t in tool_results[-10:]],
                    "publication_status": result.get("publication_status"),
                    "duplicate_draft": result.get("duplicate_draft", False),
                },
            )
            # Feed this paper's reviews into the meta-review feedback loop so the
            # recurring-weakness digest (used to sharpen later prompts) builds up
            # over the run. Best-effort; guarded.
            if self.self_retrain is not None:
                try:
                    self.self_retrain.record_review(
                        reflection_result=result.get("reflection") or result.get("self_review"),
                        peer_review=result.get("peer_review"),
                    )
                except Exception as exc:
                    log.warning("heartbeat.record_review_failed", error=str(exc))

        return {"type": "write_paper", "result": result}

    async def _act_run_scientific_tool(self, thought: dict) -> dict:
        """Execute a specific Atlas scientific tool (SymPy, NumPy, BioPython, etc.)."""
        blocked = self._safety_block_for_thought("run_scientific_tool", thought)
        if blocked:
            return blocked

        # Support both direct fields and nested action_details
        action_details = _action_details(thought)
        tool_name = thought.get("tool_name", action_details.get("tool_name", ""))
        tool_input = thought.get("tool_input", action_details.get("tool_input", ""))
        domain = thought.get("domain", action_details.get("domain", "mathematics"))
        if not isinstance(tool_input, str):
            # Models often send the JSON object itself; tools expect a string.
            # (run-03: tool_input[:60] on a dict raised KeyError and lost the whole cycle.)
            tool_input = json.dumps(tool_input, ensure_ascii=False) if tool_input is not None else ""

        config = getattr(self, "config", {})
        allowed = config.get("allowed_scientific_tools") if isinstance(config, dict) else None
        if allowed is not None and tool_name not in allowed:
            result = {"type": "run_scientific_tool", "tool_name": tool_name, "success": False,
                      "error": "tool_outside_operator_allowlist", "allowed_scientific_tools": allowed}
            record_event("operator.tool_blocked", result)
            return result

        from core.atlas_tools import assess_tool_output, get_atlas_tools
        if self._atlas_tools is None:
            self._atlas_tools = get_atlas_tools()

        if not tool_name:
            log.warning("heartbeat.run_scientific_tool.no_tool_name")
            return {"type": "run_scientific_tool", "success": False, "error": "no tool_name provided"}

        log.info("heartbeat.running_scientific_tool", tool=tool_name, domain=domain, input_preview=tool_input[:60])

        try:
            started = time.monotonic()
            # Register before invocation: a killed process still leaves an attempt.
            record_event("atlas.tool_attempt", {"tool_name": tool_name, "tool_input": tool_input, "domain": domain})
            exception = None
            try:
                result = await self._atlas_tools.run_scientific_tool(tool_name, tool_input, domain)
            except Exception as exc:
                import traceback
                exception = {"type": type(exc).__name__, "message": str(exc),
                             "traceback": traceback.format_exc()}
                record_event("atlas.tool_exception", exception)
                # Feed the same rejected-output path as returned errors. Do not
                # catch cancellation, process termination or persistence errors.
                result = "Error: tool invocation failed: " + json.dumps(exception, ensure_ascii=False)
            duration_seconds = time.monotonic() - started
            worker_metrics_fn = getattr(self._atlas_tools, "worker_metrics", None)
            worker_metrics = worker_metrics_fn() if callable(worker_metrics_fn) else {}
            assessment = assess_tool_output(result, tool_name=tool_name, tool_input=tool_input)
            if tool_name == "lean4_prove_certificate" and assessment.get("certificate_verified") is True:
                summary_obj = assessment.get("verified_summary") if isinstance(assessment.get("verified_summary"), dict) else {}
                new_code_hash = summary_obj.get("stripped_code_hash") or summary_obj.get("code_hash")
                if new_code_hash:
                    for prior_id, prior_rec in (getattr(self, "_experiment_receipts", {}) or {}).items():
                        if not isinstance(prior_rec, dict) or not prior_rec.get("certificate_verified"):
                            continue
                        prior_obs = prior_rec.get("verified_summary")
                        if not isinstance(prior_obs, dict):
                            prior_obs = ((prior_rec.get("operational_observation") or {}).get("output") or {}).get("verified_summary")
                        if not isinstance(prior_obs, dict):
                            prior_obs = {}
                        prior_hash = prior_obs.get("stripped_code_hash") or prior_obs.get("code_hash")
                        if prior_hash and prior_hash == new_code_hash:
                            assessment["duplicate_certificate"] = True
                            assessment["duplicate_of"] = prior_id
                            assessment.setdefault("markers", []).append(f"duplicate_certificate:{prior_id}")
                            break
            if config.get("require_tool_certificate", False) and not (
                assessment.get("certificate_verified") is True
                and assessment.get("input_bound") is True
            ):
                assessment["usable"] = False
                assessment["markers"].append("request-bound scientific certificate required")
            record_event("atlas.tool_assessment", {"tool_name": tool_name, "tool_input": tool_input,
                                                   "assessment": assessment})
            if not assessment["usable"]:
                self._consecutive_tool_failures[tool_name] = self._consecutive_tool_failures.get(tool_name, 0) + 1
                if self._consecutive_tool_failures[tool_name] >= 4:
                    record_event(
                        "tool.stagnation_cooldown",
                        {"tool_name": tool_name, "consecutive_failures": self._consecutive_tool_failures[tool_name]},
                    )
            else:
                self._consecutive_tool_failures[tool_name] = 0
            frontier_publish = None
            if tool_name == "frontier_verify" and getattr(self, "_frontier_board", None) is not None:
                try:
                    req = json.loads(tool_input) if isinstance(tool_input, str) else dict(tool_input)
                    cand = req.get("candidate") if isinstance(req, dict) else None
                    if cand is None and isinstance(req, dict) and req.get("candidate_path"):
                        from pathlib import Path as _P
                        cp = _P(str(req["candidate_path"])).resolve()
                        ws = self.config.get("workspace_dir")
                        if ws and cp.is_relative_to(_P(ws).resolve()) and cp.is_file() and cp.stat().st_size <= 8_388_608:
                            cand = json.loads(cp.read_text(encoding="utf-8"))
                    if isinstance(cand, dict):
                        record_bytes("frontier_verify:candidate", json.dumps(cand, sort_keys=True).encode(), "application/json")
                        frontier_publish = self._publish_open_math_candidate(
                            self._frontier_board, cand, str(self.config.get("cell_id", "agent")), "frontier_verify")
                except Exception as exc:
                    frontier_publish = {"valid": False, "verification": {"errors": [f"publish failed: {exc}"]}}
            from core.provenance import get_provenance_manager, _atomic_write_bytes
            prov_mgr = get_provenance_manager()
            provenance_record = prov_mgr.record_execution(
                tool_name=tool_name,
                tool_input=tool_input,
                tool_output=str(result),
                success=assessment["usable"] is True,
                duration_seconds=duration_seconds,
                domain=domain,
                extra={"scientific_assessment": assessment, **({"exception": exception} if exception else {})},
            )
            experiment_id = provenance_record["experiment_id"]
            prov_path_str = str(prov_mgr.base_dir / experiment_id / "provenance.json")

            if tool_name == "lean4_prove_certificate":
                try:
                    lean_req = json.loads(tool_input) if isinstance(tool_input, str) else tool_input
                    lean_src = lean_req.get("lean_code") if isinstance(lean_req, dict) else None
                    if isinstance(lean_src, str) and lean_src.strip():
                        lean_bytes = lean_src.encode("utf-8")
                        _atomic_write_bytes(prov_mgr.base_dir / experiment_id / "theorem.lean", lean_bytes)
                        record_bytes("lean4-theorem-source", lean_bytes, "text/plain")
                except Exception as exc:
                    log.warning("heartbeat.lean4_persist_source_failed", experiment_id=experiment_id, error=str(exc))

            # Retain completed tool calls, including outputs rejected by the evaluator
            self._tool_results_history.append({
                "tool_name": tool_name,
                "domain": domain,
                "input": tool_input,
                "result": result,
                "timestamp": time.time(),
                "experiment_id": experiment_id,
                "duration_seconds": duration_seconds,
                "atlas_worker": worker_metrics,
                "assessment": assessment,
                "success": assessment["usable"] is True,
                **({"exception": exception} if exception else {}),
                **({"error": "unusable_tool_output"} if not assessment["usable"] else {}),
            })
            from core.experiment_context import compact_receipt
            if not hasattr(self, "_experiment_receipts"):
                self._experiment_receipts = {}
            self._receipt_store.add(compact_receipt(self._tool_results_history[-1]))

            if not assessment["usable"]:
                log.warning(
                    "heartbeat.scientific_tool_unusable",
                    tool=tool_name,
                    markers=assessment["markers"],
                    result_preview=assessment["preview"][:120],
                )
                await self.episodic_memory.record(
                    event_type="scientific_tool_execution",
                    content=f"Rejected tool output {tool_name}: {tool_input[:80]}",
                    metadata={
                        "tool_name": tool_name, "domain": domain, "input": tool_input,
                        "result": str(result)[:500], "experiment_id": experiment_id,
                        "success": False, "error": "unusable_tool_output",
                        "provenance_path": prov_path_str,
                        "duration_seconds": round(duration_seconds, 3),
                        "atlas_worker": worker_metrics, "scientific_assessment": assessment,
                    },
                )
                return {
                    "type": "run_scientific_tool",
                    "tool_name": tool_name,
                    "success": False,
                    "error": "unusable_tool_output",
                    **({"exception": exception} if exception else {}),
                    "assessment": assessment,
                    "result": result,
                    "experiment_id": experiment_id,
                    "provenance_path": prov_path_str,
                    "duration_seconds": duration_seconds,
                    "atlas_worker": worker_metrics,
                }
            log.info("heartbeat.scientific_tool_done", tool=tool_name, result_preview=str(result)[:80])

            # Record in episodic memory
            await self.episodic_memory.record(
                event_type="scientific_tool_execution",
                content=f"Tool {tool_name}: {tool_input[:80]}",
                metadata={
                    "tool_name": tool_name,
                    "success": True,
                    "domain": domain,
                    "input": tool_input,
                    "result": str(result)[:500],
                    "experiment_id": experiment_id,
                    "provenance_path": prov_path_str,
                    "duration_seconds": round(duration_seconds, 3),
                    "atlas_worker": worker_metrics,
                    "scientific_assessment": assessment,
                },
            )

            # Feed result into world model
            await self.world_model.update_with_observations(
                [{"title": f"Scientific tool result: {tool_name}", "content": str(result)[:2000]}]
            )

            return {
                "type": "run_scientific_tool",
                "tool_name": tool_name,
                "success": True,
                "result": result,
                "experiment_id": experiment_id,
                "provenance_path": prov_path_str,
                "duration_seconds": duration_seconds,
                "atlas_worker": worker_metrics,
                "assessment": assessment,
                **({"frontier_verification": [frontier_publish]} if frontier_publish else {}),
            }
        except Exception as e:
            log.error("heartbeat.scientific_tool_error", tool=tool_name, error=str(e))
            return {"type": "run_scientific_tool", "tool_name": tool_name, "success": False, "error": str(e)}

    async def _act_peer_review_paper(self, thought: dict) -> dict:
        """
        Envía la hipótesis actual a AXIOM Atlas para:
        - Verificación de literatura real (arXiv, PubMed)
        - Ejecución de herramientas científicas (SymPy, NumPy, BioPython)
        - Peer review autónomo (AutonomousPeerReviewService)
        - Generación de paper académico validado
        """
        blocked = self._safety_block_for_thought("peer_review_paper", thought)
        if blocked:
            return blocked
        from core.atlas_bridge import AtlasBridge

        if self._atlas_bridge is None:
            atlas_config = self.config.get("atlas", {})
            if not isinstance(atlas_config, dict):
                atlas_config = {}
            self._atlas_bridge = AtlasBridge(
                timeout_seconds=atlas_config.get("peer_review_timeout_seconds"),
                model_name=atlas_config.get("model"),
            )

        if not self._atlas_bridge.available:
            log.warning("heartbeat.atlas_not_available")
            return {"type": "peer_review_paper", "success": False, "error": "Atlas no disponible"}

        hypothesis = thought.get("hypothesis", thought.get("content", ""))[:800]
        domain = thought.get("domain", "medicine")
        topic = thought.get("paper_topic", self.ctx.current_goal)

        # ── DETECTOR DE HIPÓTESIS REPETIDAS ──────────────────────────────────
        # Si A.M.Y envía variantes de la misma hipótesis ≥4 veces, forzar cambio de tema
        hyp_fingerprint = hypothesis[:120].lower().strip()
        similar_count = sum(
            1 for h in self._recent_hypotheses
            if len(set(hyp_fingerprint.split()) & set(h.split())) / max(len(hyp_fingerprint.split()), 1) > 0.5
        )
        self._recent_hypotheses.append(hyp_fingerprint)

        if similar_count >= 3:
            log.warning(
                "heartbeat.hypothesis_loop_detected",
                similar_count=similar_count,
                hypothesis_preview=hypothesis[:80],
            )
            # Forzar inmediatamente una reflexión profunda para cambiar de tema
            self.ctx.cycles_since_reflection = self.config["max_cycles_before_reflection"]
            await self.goal_stack.push_subgoal(
                parent=self.goal_stack.mission_id or "",
                description=(
                    "EXPLORAR NUEVO ÁNGULO: La hipótesis actual ya fue validada varias veces. "
                    "Investiga una pregunta claramente distinta dentro de la misión, o un método "
                    "complementario: un mecanismo no explorado, una técnica experimental diferente, "
                    "un modelo predictivo, o un análisis de los casos en que la hipótesis NO se cumple."
                ),
                priority=1.0,
            )
            return {
                "type": "peer_review_paper",
                "success": False,
                "error": "hypothesis_loop_detected — forzando cambio de tema",
            }
        # ─────────────────────────────────────────────────────────────────────

        # Gather key facts as context
        facts = [
            _belief_to_research_fact(b)
            for b in list(self.world_model.beliefs.values())[:15]
        ]

        # ── INTEGRACIÓN: Incluir resultados de herramientas en el peer review ──
        tool_results = list(getattr(self, "_tool_results_history", []))
        if tool_results:
            # Agregar resultados de herramientas como facts adicionales
            for tr in tool_results[-5:]:
                if tr.get("success") is False:
                    continue
                facts.append({
                    "subject": f"Tool:{tr.get('tool_name', 'unknown')}",
                    "predicate": "executed_with_result",
                    "object": str(tr.get("result", ""))[:500],
                    "confidence": 0.95,
                    "source": "atlas_tool_execution",
                    "experiment_id": tr.get("experiment_id", ""),
                })
        # ─────────────────────────────────────────────────────────────────────

        log.info(
            "heartbeat.sending_to_atlas",
            domain=domain,
            topic=topic[:80],
            hypothesis=hypothesis[:100],
        )

        result = await self._atlas_bridge.run_research(
            domain=domain,
            topic=topic,
            hypothesis=hypothesis,
            knowledge_facts=facts,
            max_iterations=3,
            target_score=7,
        )

        if result.get("success"):
            score = result.get("score", 0)
            accepted = result.get("accepted", False)
            paper = result.get("paper", "")
            feedback = result.get("feedback", "")

            log.info(
                "heartbeat.atlas_result",
                score=score,
                accepted=accepted,
                paper_words=len(paper.split()),
            )

            # Run AMY's local quality gate before treating Atlas output as accepted science.
            from communication.atlas_quality_gate import AtlasPaperQualityGate
            from communication.paper_generator import PAPERS_DIR
            from datetime import datetime
            import re

            review_text = result.get("review", "")
            content_body = paper if paper else (
                f"## Hypothesis\n\n{hypothesis}\n\n"
                f"## Peer Review\n\n{review_text or feedback or '(no review text)'}\n"
            )
            gate = AtlasPaperQualityGate(**self.config.get("atlas_quality_gate", {}))
            # Citation verification is network-bound and exposes a synchronous
            # compatibility API.  Keep it off the cognitive event loop.
            quality_decision = await asyncio.to_thread(
                gate.evaluate,
                paper_text=content_body,
                domain=domain,
                atlas_result=result,
            )
            original_accepted = accepted
            accepted = accepted and quality_decision.passed
            result["accepted"] = accepted
            result["quality_gate"] = quality_decision.to_dict()

            if original_accepted and not accepted:
                log.warning(
                    "heartbeat.atlas_acceptance_downgraded",
                    reasons=quality_decision.reasons,
                    score=score,
                )

            # Save accepted papers in papers/ and failed reviews in papers/quarantine/.
            if score >= 5 or original_accepted:
                target_dir = PAPERS_DIR if quality_decision.passed else PAPERS_DIR / "quarantine"
                target_dir.mkdir(parents=True, exist_ok=True)
                slug = re.sub(r"[^\w]", "_", topic[:50])
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                prefix = "ATLAS" if quality_decision.passed else "ATLAS_NEEDS_VALIDATION"
                atlas_md = target_dir / f"{prefix}_{slug}_{ts}.md"
                status_label = "ACCEPTED" if accepted else "NEEDS VALIDATION"
                quality_notes = "\n".join(f"- {reason}" for reason in quality_decision.reasons)
                if not quality_notes:
                    quality_notes = "- Passed AMY local quality gate"
                header = (
                    f"# [ATLAS {status_label}, score={score}/10]\n"
                    f"**Topic:** {topic}\n"
                    f"**Domain:** {domain}\n"
                    f"**Score:** {score}/10\n"
                    f"**AMY quality gate:** {quality_decision.status}\n\n"
                    "## AMY Quality Gate\n\n"
                    f"{quality_notes}\n\n"
                )
                atlas_md.write_text(header + quality_decision.marked_content, encoding="utf-8")
                log.info(
                    "heartbeat.atlas_paper_saved",
                    path=str(atlas_md),
                    score=score,
                    accepted=accepted,
                    quality_gate=quality_decision.status,
                )

            # Record to episodic memory
            await self.episodic_memory.record(
                event_type="atlas_peer_review",
                content=f"Atlas reviewed: {topic[:80]} | score={score}/10 accepted={accepted}",
                metadata={
                    "score": score,
                    "accepted": accepted,
                    "feedback": feedback[:400],
                    "tools_used": result.get("tools_used", []),
                    "references": result.get("references", []),
                    "quality_gate": result.get("quality_gate", {}),
                },
            )

            # Feed feedback back into world model
            if feedback:
                await self.world_model.update_with_observations(
                    [{"title": f"Peer review feedback (score {score}/10)", "content": feedback}]
                )

            # If not accepted, push improvement sub-goal
            if not accepted and (feedback or quality_decision.reasons):
                improvement = feedback[:150] if feedback else "; ".join(quality_decision.reasons)[:150]
                await self.goal_stack.push_subgoal(
                    parent=self.goal_stack.mission_id or "",
                    description=f"Address Atlas validation gap: {improvement}",
                    priority=0.9,
                )

        return {"type": "peer_review_paper", **result}

    async def _learn(self, thought: dict, action_result: dict):
        """
        Update all memory systems with what was learned.
        This is where A.M.Y actually grows.
        """
        # Record to episodic memory
        await self.episodic_memory.record(
            event_type="cognitive_cycle",
            content=thought.get("content", ""),
            metadata={
                "cycle": self.ctx.cycle_number,
                "action_type": action_result.get("type", ""),
                "focus_source": thought.get("source", ""),
            },
        )

        # Model assertions are claims, even when they cite a valid computation.
        # Neither repetition nor self-reported confidence verifies their meaning.
        new_facts = thought.get("new_facts", [])
        if not isinstance(new_facts, list):
            new_facts = []
        for fact in new_facts:
            if not isinstance(fact, dict):
                continue
            cited = fact.get("experiment_ids", [])
            if not isinstance(cited, list):
                cited = []
            cited = list(dict.fromkeys(x for x in cited if isinstance(x, str)))
            known = getattr(self, "_experiment_receipts", {})
            await self.semantic_memory.add_claim(
                subject=fact.get("subject", ""),
                predicate=fact.get("predicate", ""),
                obj=fact.get("object", ""),
                model_confidence=fact.get("confidence", 0.5),
                source=f"cycle_{self.ctx.cycle_number}",
                experiment_ids=cited,
                known_experiment_ids=[x for x in cited if x in known],
            )

        # The legacy belief updater increases confidence when "new_facts" are
        # repeated. Keep native model claims in their explicit pending store;
        # do not turn self-repetition into an independent confirmation there.
        await self.world_model.update_beliefs({**thought, "new_facts": [], "new_claims": new_facts}, action_result)

        # Update curiosity (novelty decays for explored topics)
        await self.curiosity.update(thought, action_result)

        # Retire or complete subgoals in the goal stack
        goal_id = thought.get("goal_id")
        assessment = action_result.get("assessment") if isinstance(action_result, dict) else None
        cert_ok = bool(
            isinstance(action_result, dict)
            and action_result.get("type") == "run_scientific_tool"
            and isinstance(assessment, dict)
            and assessment.get("certificate_verified") is True
            and assessment.get("input_bound") is True
            and not assessment.get("duplicate_certificate")
        )
        if cert_ok or (action_succeeded(action_result) and thought.get("new_verified_progress") is True):
            self._cycles_without_verified_gain = 0
        else:
            self._cycles_without_verified_gain += 1

        if goal_id and hasattr(self, "goal_stack") and self.goal_stack:
            goal = self.goal_stack.goals.get(goal_id)
            if goal and getattr(goal, "status", None) and getattr(goal.status, "value", "") == "active":
                goal.attempts += 1
                action_success = action_succeeded(action_result)
                if goal.depth > 0 and cert_ok and thought.get("complete_subgoal") is True:
                    await self.goal_stack.complete_goal(
                        goal_id,
                        result=f"Completed via verified certificate {action_result.get('experiment_id', '')}".strip(),
                    )
                    record_event('goal.completed_with_certificate', {
                        'goal_id': goal_id,
                        'experiment_id': action_result.get('experiment_id', ''),
                        'scientific_goal_verified_complete': True,
                    })
                else:
                    record_event('goal.execution_observed', {'goal_id': goal_id,
                        'execution_success': action_success, 'attempts': goal.attempts,
                        'scientific_goal_verified_complete': False})
                    # A program exiting successfully does not discharge a scientific goal.
                    # Budgets retire a pending subgoal; they never verify it or the root mission.
                    if goal.depth > 0 and goal.attempts >= getattr(goal, 'max_attempts', 5):
                        await self.goal_stack.retire_goal(goal_id,
                            reason=f'Attempt budget exhausted ({goal.attempts}); last execution_success={action_success}; goal not independently verified')

    async def _check_breakthrough(self, thought: dict, action_result: dict):
        """Check if we discovered something worth reporting to the human."""
        is_breakthrough = await self.breakthrough_detector.evaluate(
            thought=thought,
            action_result=action_result,
            semantic_memory=self.semantic_memory,
        )

        if is_breakthrough:
            self.ctx.last_breakthrough_time = time.time()
            report = await self.report_generator.generate(
                thought=thought,
                action_result=action_result,
                context={
                    "cycle": self.ctx.cycle_number,
                    "goal": self.ctx.current_goal,
                },
            )
            log.info("heartbeat.breakthrough", report_preview=report[:200])

    async def _reflect(self):
        """
        Periodic reflection — like stepping back and thinking about your thinking.
        Consolidates episodic memories into semantic knowledge.
        Reviews and prunes beliefs with low confidence.
        Generates new research directions.
        """
        log.info("heartbeat.reflecting", cycles_since_last=self.ctx.cycles_since_reflection)
        self.metrics.record_reflection()
        # Emit a periodic status snapshot — reflection is a natural checkpoint,
        # so health is visible in the logs/monitoring without extra tooling.
        log.info("heartbeat.status", **self.metrics.snapshot())
        await self.reflection.reflect(
            world_model=self.world_model,
            goal_stack=self.goal_stack,
            experiment_receipts=getattr(self, "_experiment_receipts", {}),
            operating_contract=self._operating_contract,
        )

        # Consolidation pass ("REM sleep"): extract recurring patterns and
        # successful-experiment skills from episodic memory. Throttled so it
        # doesn't run on every reflection.
        self._reflections_since_consolidation += 1
        if self._reflections_since_consolidation >= self._reflections_per_consolidation:
            self._reflections_since_consolidation = 0
            try:
                await self._consolidator.consolidate()
                self.metrics.record_consolidation()
                skills = await self.procedural_memory.list_skills()
                log.info("heartbeat.consolidated", skill_count=len(skills))
            except Exception as exc:
                log.warning("heartbeat.consolidation_failed", error=str(exc))

        # Self-retrain pass: recalibrate world-model belief confidences from
        # accumulated evidence (heuristic, persisted). Throttled. Previously
        # this module existed but was never run in the live loop — wiring it
        # here is what makes the "recalibrates belief confidences" claim true
        # at runtime. Guarded so a missing module is a safe no-op.
        if self.self_retrain is not None:
            self._reflections_since_retrain += 1
            if self._reflections_since_retrain >= self._reflections_per_retrain:
                self._reflections_since_retrain = 0
                try:
                    record = await self.self_retrain.retrain_world_model(
                        self.world_model, self.episodic_memory, self.semantic_memory
                    )
                    if record:
                        log.info("heartbeat.self_retrain", **(record if isinstance(record, dict) else {}))
                except Exception as exc:
                    log.warning("heartbeat.self_retrain_failed", error=str(exc))

    def _adapt_interval(self):
        """
        Adapt heartbeat frequency based on current state.
        High surprise / active experimentation → faster
        Idle / reflecting → slower
        """
        if self.ctx.surprise_level > 0.8:
            self._current_interval = self.config["focused_interval_seconds"]
        elif self.ctx.state == CognitiveState.REFLECTING:
            self._current_interval = self.config["idle_interval_seconds"]
        else:
            self._current_interval = self.config["base_interval_seconds"]

    async def _advance_to_next_mission(self, last_thought: dict, transition_reason='agent_reported_phase_end'):
        """
        Called when A.M.Y declares the current mission complete.

        Behaviour is governed by ``heartbeat.continuous_mission``:
          * False (Satisfaction Mode) — stop and hibernate to bound API usage.
          * True  — generate the next, deeper mission from what was learned
            and keep going (the autonomous "never sleeps" behaviour).
        """
        if not self.config.get("continuous_mission", False):
            log.info("heartbeat.mission_complete_hibernate", goal=self.ctx.current_goal[:120])
            await self.stop()
            return

        log.info("heartbeat.mission_complete_chaining", completed_goal=self.ctx.current_goal[:120])

        # Build context from what was learned
        known_facts = []
        for b in list(self.world_model.beliefs.values())[:15]:
            known_facts.append(f"- {b.content} (confidence {b.confidence:.0%})")
        facts_text = "\n".join(known_facts) if known_facts else "No beliefs yet"

        last_synthesis = last_thought.get("content", "")[:800]

        messages = [
            {
                "role": "system",
                "content": (
                    "You are A.M.Y's mission generator. "
                    "The agent is ending a research phase; this is not independent verification. "
                    "You manage an autonomous scientific discovery portfolio across multiple domains:\n"
                    "1. Discrete Geometry & Packing (Kissing numbers, sphere packing, lattice symmetries, Minkowski sum configurations)\n"
                    "2. Quantum Information & Topology (Braiding statistics, topological invariants, stabilizer codes, Chern numbers)\n"
                    "3. Complex Dynamical Systems & Ergodic Theory (Lyapunov spectra, strange attractors, bifurcation frontiers, KAM tori)\n"
                    "4. Additive Combinatorics & Number Theory (Sum-product bounds, Sidon sets, Freiman-Ruzsa, polynomial patterns)\n"
                    "Rotate through these domains or formulate an interdisciplinary bridge between the completed domain and the next domain. "
                    "Be specific and computationally testable. Return valid JSON only."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"## Previous phase (not verified complete)\n{self.ctx.current_goal}\nReason: {transition_reason}\n\n"
                    f"## Key Knowledge Gained\n{facts_text}\n\n"
                    f"## Final Synthesis\n{last_synthesis}\n\n"
                    "Generate the NEXT research mission rotating into a new domain or interdisciplinary connection. It should:\n"
                    "- Explore new scientific frontiers without repeating already covered ground\n"
                    "- Be specific and computationally testable\n"
                    "- Build on computational tools and mathematical techniques\n\n"
                    "Return JSON:\n"
                    "{\n"
                    '  "next_mission": "specific deep research question",\n'
                    '  "rationale": "why this domain/topic is the logical next step",\n'
                    '  "first_subgoals": ["subgoal 1", "subgoal 2", "subgoal 3"]\n'
                    "}"
                ),
            },
        ]

        if self._operating_contract:
            messages[0]["content"] += (
                "\n\n## Persistent Operating Contract\n" + self._operating_contract
                + "\nThese run constraints still apply to every proposed mission and subgoal."
            )

        try:
            import json as _json
            from cognition.reasoning import _extract_content, _clean_json, _parse_json_robust

            with evidence_span("mission.proposal", {
                "messages": messages, "previous_goal": self.ctx.current_goal,
                "operating_contract": self._operating_contract,
                "previous_goal_verified_complete": False, "transition_reason": transition_reason,
            }) as proposal:
                fast_cfg = getattr(self.reasoning, "config", {})
                fast_max_tokens = 16384
                if isinstance(fast_cfg, dict) and isinstance(fast_cfg.get("fast"), dict):
                    fast_max_tokens = max(1024, int(fast_cfg["fast"].get("max_tokens", 16384)))
                response = await self.reasoning.client.chat(
                    model=self.reasoning.fast_model,
                    messages=messages,
                    temperature=0.7,
                    max_tokens=fast_max_tokens,
                    format_json=True,
                    num_ctx=getattr(self.reasoning, "fast_ctx", 32768),
                    think=getattr(self.reasoning, "fast_think", False),
                )
                incomplete = response.get("done") is False or response.get("done_reason") == "length"
                proposal.result({"done": response.get("done"), "done_reason": response.get("done_reason"),
                                 "completion_rejected": incomplete, "interpretation_verified": False})
                if incomplete:
                    raise ValueError("incomplete mission proposal; no content extraction attempted")
            raw = _extract_content(response)
            result = _parse_json_robust(raw)

            if not isinstance(result, dict):
                raise ValueError("mission proposal must be an object")
            next_mission = result.get("next_mission", "")
            rationale = result.get("rationale", "")
            first_subgoals = result.get("first_subgoals", [])

            if (not isinstance(next_mission, str) or not next_mission.strip()
                    or not isinstance(rationale, str) or not isinstance(first_subgoals, list)
                    or any(not isinstance(sg, str) or not sg.strip() for sg in first_subgoals)):
                # Valid JSON but no mission proposed. Without this, the method
                # would no-op while the caller already reset the completion
                # streak — so A.M.Y would sit on the finished mission, re-detect
                # "complete" ~3 cycles later, and loop with zero progress.
                # Route into the same fallback as a hard error.
                raise ValueError("LLM returned empty next_mission")

            if next_mission:
                log.info(
                    "heartbeat.next_mission_generated",
                    mission=next_mission[:120],
                    rationale=rationale[:80],
                )

                # Save completed mission to episodic memory
                await self.episodic_memory.record(
                    event_type="mission_transition",
                    content=f"PHASE ENDED WITHOUT VERIFIED COMPLETION: {self.ctx.current_goal}",
                    metadata={"synthesis": last_synthesis[:500], "completion_verified": False,
                              "transition_reason": transition_reason},
                )

                # Set the new mission
                await self.goal_stack.set_mission(
                    goal=next_mission,
                    description=rationale,
                )
                self.ctx.current_goal = next_mission
                self.ctx.thoughts = []
                self._recent_queries = []
                self._mission_cycle_count = 0

                # Push first sub-goals
                for sg in first_subgoals[:4]:
                    if sg:
                        await self.goal_stack.push_subgoal(
                            parent=self.goal_stack.mission_id or "",
                            description=sg,
                            priority=0.8,
                        )

                log.info("heartbeat.new_mission_active", mission=next_mission[:100])

        except Exception as e:
            log.error("heartbeat.next_mission_error", error=str(e))
            # Fallback: push a meta-research goal
            await self.goal_stack.push_subgoal(
                parent=self.goal_stack.mission_id or "",
                description=(
                    "Design a computational experiment to validate the most promising "
                    "finding from the previous research phase"
                ),
                priority=0.9,
            )
