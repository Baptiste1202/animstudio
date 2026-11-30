"""Claude (Anthropic API) client for structured outputs.

- Model and effort come from the config (editable on the Settings page).
- `client.beta.messages.parse(output_format=Model)` constrains the answer to the model's
  JSON schema and returns it validated.
- Server-side refusal fallback (`fallbacks: "default"`, beta) is on by default for models
  that support it; a refusal that survives it raises LLMRefusal.
- The system prompt (the mode's YAML prompt) is cached: repeated calls reuse it.
- Every call is written to the cost log, priced from its token usage.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anthropic
from pydantic import ValidationError

from animstudio.core.config import AppConfig
from animstudio.core.costs import CostLog, claude_cost
from animstudio.core.schemas import CostEntry
from animstudio.llm.base import Check, LLMError, LLMRefusal, T

FALLBACK_BETA = "server-side-fallback-2026-07-01"
NO_SERVER_FALLBACK = ("claude-haiku",)   # Haiku has no server-side fallback


class ClaudeClient:
    name = "claude"

    def __init__(self, cfg: AppConfig, api_key: str, costs: CostLog):
        self.cfg = cfg
        self.costs = costs
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2)

    def _request(self, *, output_model, system: str, messages: list[dict]):
        llm = self.cfg.llm
        kwargs: dict = dict(
            model=llm.model,
            max_tokens=llm.max_tokens,
            system=system,
            messages=messages,
            output_format=output_model,
            output_config={"effort": llm.effort},
            cache_control={"type": "ephemeral"},
        )
        if llm.fallbacks and not llm.model.startswith(NO_SERVER_FALLBACK):
            kwargs.update(betas=[FALLBACK_BETA], fallbacks=llm.fallbacks)
        return self.client.beta.messages.parse(**kwargs)

    def _log(self, resp, purpose: str, project_id: str | None) -> None:
        served_by = getattr(resp, "model", None) or self.cfg.llm.model
        usage = resp.usage
        tokens = (usage.input_tokens or 0) + (usage.output_tokens or 0)
        self.costs.record(CostEntry(
            project_id=project_id, step=f"llm:{purpose}", provider="anthropic", model=served_by,
            units=tokens, unit_label="tokens",
            usd=claude_cost(self.cfg.llm.prices_usd_per_mtok, served_by, usage),
            estimated=True, request_id=getattr(resp, "id", "") or "",
            note=f"in={usage.input_tokens} out={usage.output_tokens} "
                 f"cache_read={getattr(usage, 'cache_read_input_tokens', 0)}",
        ))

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
        messages: list[dict] = [{"role": "user", "content": user}]
        for attempt in (1, 2):
            try:
                resp = self._request(output_model=output_model, system=system, messages=messages)
            except ValidationError as e:
                # Should not happen with constrained decoding; retry once anyway.
                if attempt == 2:
                    raise LLMError(f"réponse JSON invalide après relance : {e}") from e
                messages.append({"role": "user", "content": f"Ta réponse ne respectait pas le format demandé : {e}. "
                                                            "Renvoie un JSON conforme."})
                continue
            except anthropic.APIStatusError as e:
                raise LLMError(f"API Anthropic : HTTP {e.status_code} {e.message}") from e
            except anthropic.APIConnectionError as e:
                raise LLMError("API Anthropic injoignable (connexion)") from e

            self._log(resp, purpose, project_id)
            if resp.stop_reason == "refusal":
                details = getattr(resp, "stop_details", None)
                raise LLMRefusal(getattr(details, "category", None), getattr(details, "explanation", None))
            if resp.stop_reason == "max_tokens":
                raise LLMError("réponse tronquée (max_tokens atteint) : augmente llm.max_tokens")
            value = resp.parsed_output
            if value is None:
                raise LLMError("réponse sans contenu JSON")
            problems = check(value) if check else []
            if not problems:
                return value
            if attempt == 2:
                raise LLMError("réponse incohérente après relance : " + " ; ".join(problems))
            # Replay the assistant turn unchanged (thinking blocks included), then the problems.
            messages.append({"role": "assistant", "content": _replayable(resp.content)})
            messages.append({"role": "user", "content": "Corrige ta réponse. Problèmes relevés :\n- "
                                                        + "\n- ".join(problems)})
        raise LLMError("unreachable")


def _replayable(blocks) -> list[dict]:
    out = []
    for b in blocks:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})   # drop the SDK-only parsed_output field
        else:
            out.append(b.to_dict())
    return out
