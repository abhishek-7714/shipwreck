"""OpenAI-compatible adapter (optional `openai` extra). Same contract and retry policy as the Anthropic adapter:
one strict function tool `act`, tool_choice auto, no history, provider default sampling. --effort is sent as
reasoning_effort ('none' omits it for models without one) and recorded in the header."""
from __future__ import annotations

from ..errors import HarnessFailure
from .llm_common import ACT_DESCRIPTION, ACT_SCHEMA, LLMAgent, Transient, user_message

ACT_FUNCTION = {"type": "function",
                "function": {"name": "act", "description": ACT_DESCRIPTION, "parameters": ACT_SCHEMA, "strict": True}}


_QUOTA_MARKERS = ("insufficient_quota", "no credits", "exceeded your current quota", "check your plan and billing")


def _out_of_quota(e) -> bool:
    return getattr(e, "status_code", None) == 429 and any(m in str(e).lower() for m in _QUOTA_MARKERS)


class OpenAIAgent(LLMAgent):
    provider = "openai"

    def _client(self, dry_run):
        if dry_run:
            from .fake import FakeOpenAIClient
            return FakeOpenAIClient()
        import openai
        return openai.OpenAI(max_retries=2)

    def header(self) -> dict:
        return {**super().header(), "sampling": "provider default"}

    def _request(self, obs, error):
        try:
            import openai
            transient, fatal = (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError), \
                openai.APIStatusError
        except ImportError:  # dry-run without the optional extra
            transient, fatal = (), ()
        if self._use_responses():
            return self._request_responses(obs, error, transient, fatal)
        try:
            resp = self.client.chat.completions.create(
                model=self.model, tools=[ACT_FUNCTION], tool_choice="auto",
                **({} if self.effort == "none" else {"reasoning_effort": self.effort}),
                messages=[{"role": "system", "content": self.rules},
                          {"role": "user", "content": user_message(obs, error)}])
        except transient as e:
            if _out_of_quota(e):  # billing/quota 429s never recover by retrying
                raise HarnessFailure(f"out of credits/quota: {e}") from e
            raise Transient(f"{type(e).__name__}: {e}") from e
        except fatal as e:  # other 4xx: a harness/config bug, not a game decision
            raise HarnessFailure(f"{e.status_code} {e.message}") from e
        u, choice = resp.usage, resp.choices[0]
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        usage = {"input_tokens": (u.prompt_tokens or 0) - cached, "output_tokens": u.completion_tokens or 0,
                 "cache_read_input_tokens": cached}
        refusal = getattr(choice.message, "refusal", None)
        meta = {"stop_reason": "refusal" if refusal else choice.finish_reason, "request_id": getattr(resp, "id", None),
                "output_tokens": usage["output_tokens"], **({"stop_details": {"explanation": refusal}} if refusal else {})}
        stop = "refusal" if refusal else "max_tokens" if choice.finish_reason == "length" else "ok"
        calls = [c.function.arguments for c in (choice.message.tool_calls or []) if c.function.name == "act"]
        return stop, calls, meta, usage

    def _use_responses(self) -> bool:
        """OpenAI's own API needs /v1/responses for tools + reasoning on newer models; OpenAI-compatible
        servers (Ollama, OpenRouter, set via OPENAI_BASE_URL) only speak chat.completions."""
        base = str(getattr(self.client, "base_url", ""))
        return hasattr(self.client, "responses") and "api.openai.com" in base

    def _request_responses(self, obs, error, transient, fatal):
        try:
            resp = self.client.responses.create(
                model=self.model, instructions=self.rules, store=False, tool_choice="auto",
                tools=[{"type": "function", "name": "act", "description": ACT_DESCRIPTION,
                        "parameters": ACT_SCHEMA, "strict": True}],
                **({} if self.effort == "none" else {"reasoning": {"effort": self.effort}}),
                input=[{"role": "user", "content": user_message(obs, error)}])
        except transient as e:
            if _out_of_quota(e):  # billing/quota 429s never recover by retrying
                raise HarnessFailure(f"out of credits/quota: {e}") from e
            raise Transient(f"{type(e).__name__}: {e}") from e
        except fatal as e:
            raise HarnessFailure(f"{e.status_code} {e.message}") from e
        u = resp.usage
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        usage = {"input_tokens": (u.input_tokens or 0) - cached, "output_tokens": u.output_tokens or 0,
                 "cache_read_input_tokens": cached}
        refusal = next((c.refusal for item in resp.output if item.type == "message"
                        for c in item.content if getattr(c, "type", "") == "refusal"), None)
        incomplete = resp.status == "incomplete"
        reason = getattr(getattr(resp, "incomplete_details", None), "reason", None)
        meta = {"stop_reason": "refusal" if refusal else (reason or resp.status), "request_id": resp.id,
                "output_tokens": usage["output_tokens"], "api": "responses",
                **({"stop_details": {"explanation": refusal}} if refusal else {})}
        stop = "refusal" if refusal else "max_tokens" if incomplete and reason == "max_output_tokens" else "ok"
        calls = [item.arguments for item in resp.output if item.type == "function_call" and item.name == "act"]
        return stop, calls, meta, usage

    def _complete(self, system, user):
        import openai
        try:
            if self._use_responses():
                resp = self.client.responses.create(
                    model=self.model, instructions=system, store=False, input=[{"role": "user", "content": user}],
                    **({} if self.effort == "none" else {"reasoning": {"effort": self.effort}}))
                u = resp.usage
                return resp.output_text, {"input_tokens": u.input_tokens or 0, "output_tokens": u.output_tokens or 0}
            resp = self.client.chat.completions.create(
                model=self.model, **({} if self.effort == "none" else {"reasoning_effort": self.effort}),
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError) as e:
            if _out_of_quota(e):
                raise HarnessFailure(f"out of credits/quota: {e}") from e
            raise Transient(f"{type(e).__name__}: {e}") from e
        except openai.APIStatusError as e:
            raise HarnessFailure(f"{e.status_code} {e.message}") from e
        u = resp.usage
        return resp.choices[0].message.content or "", {"input_tokens": u.prompt_tokens or 0,
                                                       "output_tokens": u.completion_tokens or 0}
