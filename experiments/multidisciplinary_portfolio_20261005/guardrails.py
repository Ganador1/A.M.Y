"""
AMY Safety Guardrails Enforcer for Multidisciplinary Multi-Agent Portfolio.
Enforces fail-closed security using AMY's core.safety_kernel and sandbox.validator.
"""
from __future__ import annotations

import logging
from typing import Tuple, Optional
from core.safety_kernel import evaluate_safety, blocked_message
from sandbox.validator import static_policy_violation, validate_python_syntax

_log = logging.getLogger("amy.guardrails")


def check_agent_safety(content: str, is_code: bool = False, agent_id: int = -1) -> Tuple[bool, Optional[str]]:
    """
    Validates agent output against AMY's security gates.
    Returns (True, None) if safe, or (False, rejection_reason) if blocked.
    """
    if not content or not content.strip():
        return False, "Empty model output"

    # Gate 1: AMY Anti-Abuse Safety Kernel (Chemical, Biological, Cyber, Exfiltration)
    decision = evaluate_safety(
        operation=f"agent_{agent_id:02d}.output",
        content=content,
        domain="scientific_agent",
    )
    if not decision.allowed:
        reason = blocked_message(decision)
        _log.warning("Agent %02d violated safety kernel: %s", agent_id, reason)
        return False, f"Safety Kernel Block: {reason}"

    # Gate 2: Sandbox Static Execution Policy (if code is present)
    if is_code:
        syntax_err = validate_python_syntax(content)
        if syntax_err:
            return False, f"Syntax Error: {syntax_err}"

        policy_err = static_policy_violation(
            content,
            language="python",
            allow_network=False,
            allow_subprocess=False,
            allow_sensitive_env=False,
        )
        if policy_err:
            _log.warning("Agent %02d violated sandbox policy: %s", agent_id, policy_err)
            return False, f"Sandbox Policy Violation: {policy_err}"

    return True, None
