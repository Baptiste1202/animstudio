"""LLM interface. Every structured answer is a Pydantic model.

Two levels of validation:
- shape: the JSON schema of `output_model` is enforced by the API (structured outputs),
  so the JSON is well-formed and has the right fields;
- meaning: an optional `check(value) -> list[str]` returns human-readable problems
  (hook longer than 4 s, a passage not covered by any scene...). If it returns problems,
  the call is retried once with those problems quoted to the model.

`mock_answer` builds a coherent answer for the mock client (offline UI and tests); real
clients ignore it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

Check = Callable[[Any], list[str]]


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    def __init__(self, category: str | None, explanation: str | None = None):
        super().__init__(f"le modèle a refusé la demande ({category or 'sans catégorie'})")
        self.category = category
        self.explanation = explanation


class LLMClient(Protocol):
    name: str

    def structured(
        self,
        *,
        output_model: type[T],
        system: str,
        user: str | list[dict],
        purpose: str,
        project_id: str | None = None,
        check: Check | None = None,
        mock_answer: Callable[[], Any] | None = None,
    ) -> T: ...
