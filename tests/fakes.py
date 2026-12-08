"""Test doubles for chat models."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class _Runnable:
    def __init__(self, fn):
        self._fn = fn

    def invoke(self, prompt: Any):
        return self._fn(prompt)


class FakeStructuredLLM:
    """Duck-types `with_structured_output(schema).invoke(prompt)`.

    `responses` maps schema class name -> value or callable(prompt) -> value.
    Every prompt is recorded in `.prompts` for assertions.
    """

    def __init__(self, responses: dict[str, Any]):
        self.responses = responses
        self.prompts: list[str] = []

    def with_structured_output(self, schema, **_):
        def run(prompt):
            self.prompts.append(str(prompt))
            value = self.responses[schema.__name__]
            value = value(prompt) if callable(value) else value
            if isinstance(value, Exception):
                raise value
            return schema.model_validate(value) if isinstance(value, dict) else value

        return _Runnable(run)


class ScriptedChatModel(BaseChatModel):
    """A chat model that replays a fixed list of AIMessages (with tool calls).

    Supports `bind_tools` (used by the agent loop) and `with_structured_output`
    (used inside the qualitative tool) so a whole agent run can be exercised offline.
    """

    script: list[AIMessage]
    structured: dict[str, Any] = {}
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return FakeStructuredLLM(self.structured).with_structured_output(schema)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if self.calls >= len(self.script):
            raise RuntimeError("ScriptedChatModel ran out of scripted responses")
        msg = self.script[self.calls]
        object.__setattr__(self, "calls", self.calls + 1)
        return ChatResult(generations=[ChatGeneration(message=msg)])
