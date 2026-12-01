"""Anthropic adapter (official `anthropic` SDK).

Rules in `system` with cache_control ephemeral (tools + system are the cached prefix); one strict tool `act` with
tool_choice auto (forced any/tool returns 400 on claude-opus-5-5 / claude-sonnet-5-5); adaptive thinking with an
explicit output_config.effort; stop_reason checked before content (refusal -> parse failure, stop_details logged).
NO server-side `fallbacks`: a silent model switch would corrupt a per-model benchmark (build/PLAN.md B3).
"""
from __future__ import annotations

from ..errors import HarnessFailure
from .llm_common import ACT_DESCRIPTION, ACT_SCHEMA, LLMAgent, Transient, user_message

MAX_TOKENS = 16000
ACT_TOOL = {"name": "act", "description": ACT_DESCRIPTION, "input_schema": ACT_SCHEMA, "strict": True}
STOPS = {"refusal": "refusal", "max_tokens": "max_tokens"}


class AnthropicAgent(LLMAgent):
    provider, efforts = "anthropic", ("low", "medium", "high", "xhigh", "max")

    def _client(self, dry_run):
        if dry_run:
            from .fake import FakeAnthropicClient
            return FakeAnthropicClient()
        import anthropic
        return anthropic.Anthropic(max_retries=2)

    def header(self) -> dict:
        return {**super().header(), "thinking": "adaptive", "max_tokens": MAX_TOKENS}

    def request_kwargs(self, obs, error) -> dict:
        return dict(model=self.model, max_tokens=MAX_TOKENS, tools=[ACT_TOOL], tool_choice={"type": "auto"},
                    system=[{"type": "text", "text": self.rules, "cache_control": {"type": "ephemeral"}}],
                    thinking={"type": "adaptive"}, output_config={"effort": self.effort},
                    messages=[{"role": "user", "content": user_message(obs, error)}])

    def _request(self, obs, error):
        import anthropic
        try:
            resp = self.client.messages.create(**self.request_kwargs(obs, error))
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError) as e:
            raise Transient(f"{type(e).__name__}: {e}") from e   # includes timeouts and 5xx/529
        except anthropic.APIStatusError as e:  # other 4xx: a harness/config bug, not a game decision
            raise HarnessFailure(f"{e.status_code} {e.message}") from e
        usage = {k: getattr(resp.usage, k, 0) for k in
                 ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
        meta = {"stop_reason": resp.stop_reason, "request_id": getattr(resp, "_request_id", None),
                "output_tokens": usage["output_tokens"]}
        sd = getattr(resp, "stop_details", None)
        if resp.stop_reason == "refusal" and sd:
            meta["stop_details"] = {"category": getattr(sd, "category", None),
                                    "explanation": getattr(sd, "explanation", None)}
        calls = [b.input for b in resp.content if b.type == "tool_use" and b.name == "act"]
        return STOPS.get(resp.stop_reason, "ok"), calls, meta, usage

    def _complete(self, system, user):
        import anthropic
        try:
            resp = self.client.messages.create(model=self.model, max_tokens=MAX_TOKENS, system=system,
                                               thinking={"type": "adaptive"}, output_config={"effort": self.effort},
                                               messages=[{"role": "user", "content": user}])
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError) as e:
            raise Transient(f"{type(e).__name__}: {e}") from e
        except anthropic.APIStatusError as e:
            raise HarnessFailure(f"{e.status_code} {e.message}") from e
        if resp.stop_reason == "refusal":
            raise HarnessFailure("debrief reply was a refusal")
        usage = {k: getattr(resp.usage, k, 0) for k in
                 ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
        return "".join(b.text for b in resp.content if b.type == "text"), usage
