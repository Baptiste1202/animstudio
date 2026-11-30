"""Mock LLM for UI development and tests: no network, no cost.

Answers come from registered fixtures (`register_fixture(Model, factory)`), or are
built generically from the model's fields when no fixture exists.
"""

from __future__ import annotations

import types
import typing
from collections.abc import Callable
from enum import Enum
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from animstudio.llm.base import Check, LLMError, T

_FIXTURES: dict[type, Callable[[str | list[dict]], BaseModel]] = {}


def register_fixture(model: type[BaseModel], factory: Callable[[str | list[dict]], BaseModel]) -> None:
    _FIXTURES[model] = factory


class MockLLM:
    name = "mock"

    def __init__(self):
        self.calls: list[dict] = []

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
    ) -> T:
        self.calls.append({"purpose": purpose, "model": output_model.__name__, "project_id": project_id})
        factory = _FIXTURES.get(output_model)
        if mock_answer is not None:
            value = mock_answer()
        else:
            value = factory(user) if factory else fake_instance(output_model)
        problems = check(value) if check else []
        if problems:
            raise LLMError("fixture mock incohérente : " + " ; ".join(problems))
        return value  # type: ignore[return-value]


def fake_instance(model: type[BaseModel]) -> BaseModel:
    """Smallest valid instance of a Pydantic model (required fields filled, defaults kept)."""
    data: dict[str, Any] = {}
    for name, field in model.model_fields.items():
        if field.is_required():
            data[name] = _fake_value(field.annotation, name)
    return model.model_validate(data)


def _fake_value(tp: Any, name: str) -> Any:
    origin = get_origin(tp)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(tp) if a is not type(None)]
        return _fake_value(args[0], name)
    if origin is Literal:
        return get_args(tp)[0]
    if origin in (list, typing.List, set, tuple):
        args = get_args(tp)
        if origin is tuple and args:
            return tuple(_fake_value(a, name) for a in args if a is not Ellipsis)
        return [_fake_value(args[0], name)] if args else []
    if origin in (dict, typing.Dict):
        return {}
    if isinstance(tp, type):
        if issubclass(tp, BaseModel):
            return fake_instance(tp).model_dump()
        if issubclass(tp, Enum):
            return next(iter(tp)).value
        if tp is bool:
            return False
        if tp is int:
            return 1
        if tp is float:
            return 1.0
        if tp is str:
            return f"({name} simulé)"
    return None
