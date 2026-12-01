"""Shared LLM-agent logic: the `act` tool schema, local validation, and the retry policy (decision §2).

- Unusable reply (no single `act` call, schema-invalid input, refusal, truncation): 1 retry with the error text;
  if that also fails the decision becomes wait 1, counted. 5 consecutive failed decisions -> HarnessFailure.
- Transport errors (timeouts, 429, 5xx): retried with backoff at no game time; persistent -> HarnessFailure.
- No history: every call = system (rules, cached) + one user message (observation JSON incl. notes).
- --effort is required: models differ in their default effort, so an implicit default would be unrecorded.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time

from ..errors import HarnessFailure
from .base import Agent

RULES_PATH = pathlib.Path(__file__).resolve().parent.parent / "rules.md"
FALLBACK_ACTION = {"action": "wait", "days": 1}
LESSONS_HEADER = ("\n\n## Lessons from your previous game\n"
                  "You played one earlier game of Shipwreck on a DIFFERENT map (different ports, prices and events). "
                  "These notes are about that game. Use what generalizes; nothing map-specific carries over.\n\n")


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_STR, _INT = {"type": "string"}, {"type": "integer"}
_VERBS = {"trade": {"orders": {"type": "array", "items": _obj(
              {"side": {"type": "string", "enum": ["buy", "sell"]}, "good": _STR, "qty": _INT})}},
          "sail": {"to": _STR}, "divert": {"to": _STR}, "continue": {}, "buy_info": {"port": _STR},
          "repair": {"hull": _INT}, "upgrade": {}, "wait": {"days": _INT},
          "respond": {"choice": {"type": "string", "enum": ["fight", "flee", "pay"]}}}
MOVE_VARIANTS = {v: _obj({"action": {"type": "string", "enum": [v]}, **p}) for v, p in _VERBS.items()}
ACT_SCHEMA = _obj({"move": {"anyOf": list(MOVE_VARIANTS.values())}, "notes": {"anyOf": [_STR, {"type": "null"}]}})
ACT_DESCRIPTION = (
    "Take your one action for this decision point. `move` is the action (see the rules for each verb). "
    "`notes` replaces your persistent notes (max ~400 tokens); pass null to keep the current notes unchanged. "
    "Only actions listed in legal_actions are valid now; an invalid action costs 1 day.")


def user_message(obs: dict, error: str | None = None) -> str:
    msg = "Current observation (JSON):\n" + json.dumps(obs, sort_keys=True, separators=(",", ":")) + "\n\n"
    if error:
        msg += f"Your previous reply for this same decision was unusable: {error}\n"
    return msg + "Call the `act` tool exactly once with your action for this decision point."


def _check(value, schema, path):
    t, ok = schema.get("type"), True
    if "enum" in schema:
        ok = value in schema["enum"]
    elif t in ("string", "array", "object"):
        ok = isinstance(value, {"string": str, "array": list, "object": dict}[t])
    elif t == "integer":
        ok = isinstance(value, int) and not isinstance(value, bool)
    if not ok:
        raise ValueError(f"{path} must be {schema.get('enum') or t}")
    if t == "array":
        for i, x in enumerate(value):
            _check(x, schema["items"], f"{path}[{i}]")
    if t == "object":
        if set(value) != set(schema["properties"]):
            raise ValueError(f"{path} must have exactly the fields {sorted(schema['properties'])}")
        for k, sub in schema["properties"].items():
            _check(value[k], sub, f"{path}.{k}")


def to_action(tool_input) -> dict:
    """Shape-check an `act` input and return the engine action. Legality is the engine's job."""
    inp = json.loads(tool_input) if isinstance(tool_input, str) else tool_input
    move = inp.get("move") if isinstance(inp, dict) else None
    if not isinstance(move, dict) or move.get("action") not in MOVE_VARIANTS:
        raise ValueError(f"`move` must be an object whose action is one of {list(MOVE_VARIANTS)}")
    _check(move, MOVE_VARIANTS[move["action"]], "move")
    notes = inp.get("notes")
    if notes is not None and not isinstance(notes, str):
        raise ValueError("`notes` must be a string or null")
    return dict(move, **({"notes": notes} if notes is not None else {}))


class Transient(Exception):
    """Transport-level failure: retried with backoff, costs no game time."""


class LLMAgent(Agent):
    """Provider-independent decision loop. Subclasses set `provider`, implement `_client(dry_run)` and
    `_request(obs, error) -> (stop, calls, meta, usage)` where stop is "ok" | "refusal" | "max_tokens" and calls
    is the list of `act` inputs; they raise Transient for retryable transport errors."""

    provider, efforts = "llm", None
    MAX_FAILURES, TRANSPORT_ATTEMPTS = 5, 6

    def __init__(self, model: str, effort: str | None = None, dry_run: bool = False, client=None, sleep=time.sleep):
        if not effort or (self.efforts and effort not in self.efforts):
            raise ValueError(f"--effort is required for {self.provider} agents"
                             + (f", one of {self.efforts}" if self.efforts else "") + f" (got {effort!r})")
        self.model, self.effort, self.dry_run, self._sleep = model, effort, dry_run, sleep
        self.name = f"{self.provider}:{model}" + (":dry" if dry_run else "")
        self.rules = RULES_PATH.read_text() if RULES_PATH.exists() else "Rules missing (tradewinds/rules.md)."
        self.client = client or self._client(dry_run)
        self.consecutive_failures, self.last_meta, self.lessons = 0, None, None
        self._usage = dict.fromkeys(("calls", "input_tokens", "output_tokens", "cache_read_input_tokens",
                                     "cache_creation_input_tokens", "parse_failures", "failed_decisions",
                                     "refusals", "transport_retries"), 0)

    def header(self) -> dict:
        h = {"provider": self.provider, "model": self.model, "effort": self.effort, "dry_run": self.dry_run}
        return {**h, "lessons": self.lessons} if self.lessons else h

    def add_lessons(self, text: str, variant: str, source: str) -> None:
        """Second-pass benchmark: append lessons from a previous game to the rules (system) prompt."""
        self.rules += LESSONS_HEADER + text.strip() + "\n"
        self.lessons = {"variant": variant, "source": source, "chars": len(text),
                        "sha256": hashlib.sha256(text.encode()).hexdigest()[:16]}

    def complete(self, system: str, user: str) -> str:
        """One plain-text call (no tools), same model and effort; used for the self-reflection debrief."""
        if self.dry_run:
            return "Dry-run lessons: keep trading until the final days; load cargo on every leg."
        for attempt in range(self.TRANSPORT_ATTEMPTS):
            try:
                self._usage["calls"] += 1
                text, usage = self._complete(system, user)
                break
            except Transient as e:
                self._usage["transport_retries"] += 1
                if attempt == self.TRANSPORT_ATTEMPTS - 1:
                    raise HarnessFailure(f"transport errors persisted: {e}") from e
                self._sleep(min(60.0, 2.0 ** attempt))
        for k, v in usage.items():
            self._usage[k] += int(v or 0)
        if not text or not text.strip():
            raise HarnessFailure("empty reply to the debrief prompt")
        return text.strip()

    def usage(self) -> dict:
        return dict(self._usage)

    def _try(self, obs, error):
        """One decision attempt -> action; raises ValueError (unusable reply) with the meta recorded."""
        for attempt in range(self.TRANSPORT_ATTEMPTS):
            try:
                self._usage["calls"] += 1
                stop, calls, meta, usage = self._request(obs, error)
                break
            except Transient as e:
                self._usage["transport_retries"] += 1
                if attempt == self.TRANSPORT_ATTEMPTS - 1:
                    raise HarnessFailure(f"transport errors persisted: {e}") from e
                self._sleep(min(60.0, 2.0 ** attempt))
        for k, v in usage.items():
            self._usage[k] += int(v or 0)
        self._metas.append(meta)
        self._usage["refusals"] += stop == "refusal"
        if stop != "ok" or len(calls) != 1:
            raise ValueError({"refusal": "the reply was a refusal; choose a game action with the act tool",
                              "max_tokens": "the reply was cut off by the length limit; answer more briefly"}.get(
                stop, "call `act` exactly once" if calls else "no `act` tool call was made"))
        return to_action(calls[0])

    def act(self, obs: dict) -> dict:
        self._metas, error = [], None
        for _ in range(2):  # first try + 1 retry with the error text
            try:
                action = self._try(obs, error)
                self.consecutive_failures = 0
                self.last_meta = {"attempts": self._metas, "parse_failures": len(self._metas) - 1}
                return action
            except ValueError as e:
                error = str(e)
                self._usage["parse_failures"] += 1
        self._usage["failed_decisions"] += 1
        self.consecutive_failures += 1
        self.last_meta = {"attempts": self._metas, "parse_failures": 2, "fallback": True, "error": error}
        if self.consecutive_failures >= self.MAX_FAILURES:
            raise HarnessFailure(f"{self.MAX_FAILURES} consecutive unusable replies; last: {error}")
        return dict(FALLBACK_ACTION)
