"""Test doubles for chat models."""

from __future__ import annotations

from typing import Any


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

    def with_structured_output(self, schema):
        def run(prompt):
            self.prompts.append(str(prompt))
            value = self.responses[schema.__name__]
            value = value(prompt) if callable(value) else value
            if isinstance(value, Exception):
                raise value
            return schema.model_validate(value) if isinstance(value, dict) else value

        return _Runnable(run)
