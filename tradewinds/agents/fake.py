"""Dry-run fake clients: no network, deterministic, and they assert the request shape the benchmark relies on.

The fake "model" plays the greedy baseline. To exercise the retry path it sometimes (keyed on the observation)
returns no tool call, a schema-invalid input or a refusal on the first try, then answers correctly when the
request carries the error text.
"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace as NS

from ..rng import u
from .llm_common import MOVE_VARIANTS

P_NO_CALL, P_BAD_INPUT, P_REFUSAL = 0.04, 0.03, 0.01


def _obs_from_prompt(text: str) -> tuple[dict, bool]:
    body = text.split("Current observation (JSON):\n", 1)[1]
    return json.loads(body.split("\n", 1)[0]), "previous reply for this same decision was unusable" in text


def _fake_decision(text: str):
    """-> ("ok", tool_input) | ("no_call", None) | ("bad", tool_input) | ("refusal", None)"""
    from ..baselines import GreedyAgent
    obs, is_retry = _obs_from_prompt(text)
    action = GreedyAgent().act(obs)
    variant = MOVE_VARIANTS[action["action"]]
    move = {k: action[k] for k in variant["properties"]}
    good = {"move": move, "notes": None if u(0, "fake_notes", text) < 0.8 else f"day {obs.get('day')}: greedy plan"}
    if is_retry:
        return "ok", good
    x = u(0, "fake_fail", hashlib.sha256(text.encode()).hexdigest())
    if x < P_NO_CALL:
        return "no_call", None
    if x < P_NO_CALL + P_BAD_INPUT:
        return "bad", {"move": {**move, "unexpected": 1}, "notes": None}
    if x < P_NO_CALL + P_BAD_INPUT + P_REFUSAL:
        return "refusal", None
    return "ok", good


def _approx_tokens(s: str) -> int:
    return max(1, len(s) // 4)


class _FakeAnthropicMessages:
    def __init__(self):
        self.cached = False

    def create(self, **kw):
        assert kw["tool_choice"] == {"type": "auto"}, "forced tool_choice 400s on current models"
        assert "fallbacks" not in kw and "betas" not in kw, "no server-side fallbacks in the benchmark"
        assert kw["tools"][0]["name"] == "act" and kw["tools"][0]["strict"] is True
        assert kw["thinking"] == {"type": "adaptive"}
        assert kw["output_config"]["effort"] in ("low", "medium", "high", "xhigh", "max"), "effort must be explicit"
        assert kw["system"][-1]["cache_control"] == {"type": "ephemeral"}
        assert len(kw["messages"]) == 1 and kw["messages"][0]["role"] == "user", "no conversation history"
        text = kw["messages"][0]["content"]
        kind, tool_input = _fake_decision(text)
        sys_tok = _approx_tokens(kw["system"][0]["text"]) + 400
        usage = NS(input_tokens=_approx_tokens(text), output_tokens=60 if kind != "refusal" else 5,
                   cache_read_input_tokens=sys_tok if self.cached else 0,
                   cache_creation_input_tokens=0 if self.cached else sys_tok)
        self.cached = True
        content, stop, details = [NS(type="text", text="Thinking about the voyage.")], "end_turn", None
        if kind == "refusal":
            content, stop = [], "refusal"
            details = NS(category=None, explanation="fake refusal (dry run)")
        elif kind in ("ok", "bad"):
            content.append(NS(type="tool_use", name="act", id="toolu_fake", input=tool_input))
            stop = "tool_use"
        return NS(stop_reason=stop, stop_details=details, content=content, usage=usage, _request_id="req_fake")


class FakeAnthropicClient:
    def __init__(self):
        self.messages = _FakeAnthropicMessages()


class _FakeOpenAICompletions:
    def create(self, **kw):
        assert kw["tool_choice"] == "auto"
        assert kw["tools"][0]["function"]["name"] == "act" and kw["tools"][0]["function"]["strict"] is True
        assert [m["role"] for m in kw["messages"]] == ["system", "user"], "no conversation history"
        text = kw["messages"][1]["content"]
        kind, tool_input = _fake_decision(text)
        calls, refusal, finish = None, None, "stop"
        if kind == "refusal":
            refusal = "fake refusal (dry run)"
        elif kind in ("ok", "bad"):
            calls = [NS(type="function", id="call_fake",
                        function=NS(name="act", arguments=json.dumps(tool_input)))]
            finish = "tool_calls"
        msg = NS(content=None, refusal=refusal, tool_calls=calls)
        usage = NS(prompt_tokens=_approx_tokens(text) + 1000, completion_tokens=60,
                   prompt_tokens_details=NS(cached_tokens=1000))
        return NS(choices=[NS(message=msg, finish_reason=finish)], usage=usage, id="chatcmpl_fake")


class FakeOpenAIClient:
    def __init__(self):
        self.chat = NS(completions=_FakeOpenAICompletions())
