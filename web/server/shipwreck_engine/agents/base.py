"""Agent interface (build/PLAN.md contract)."""
from __future__ import annotations


class Agent:
    name: str = "agent"

    def act(self, obs: dict) -> dict:
        """Return one action dict for the observation."""
        raise NotImplementedError

    def usage(self) -> dict:
        """Token usage and harness counters; {} for scripted baselines."""
        return {}
