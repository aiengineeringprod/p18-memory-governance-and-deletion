"""Fault plans for the deletion lab. Deny by default: a plan other than 'none' needs the setting.

- vector_timeout_once: the first delete on memory_vectors commits, then the reply is lost.
  This is the unknown-outcome case. The bounded retry confirms the state.
- cache_unavailable: recall_cache refuses every delete. Verification then finds residue.
"""

from typing import Literal

from ..contracts import DomainError

Decision = Literal["none", "lost_reply", "unavailable"]


class FaultPlan:
    def __init__(self, scenario: str, allowed: bool):
        if scenario != "none" and not allowed:
            raise DomainError(
                403,
                "FAULT_INJECTION_DISABLED",
                "Fault injection is disabled in this deployment",
                "authorization",
            )
        self.scenario = scenario

    def decide(self, store: str, attempt: int) -> Decision:
        if self.scenario == "vector_timeout_once" and store == "memory_vectors" and attempt == 1:
            return "lost_reply"
        if self.scenario == "cache_unavailable" and store == "recall_cache":
            return "unavailable"
        return "none"
