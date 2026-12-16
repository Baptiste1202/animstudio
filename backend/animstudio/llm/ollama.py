"""Local LLM through Ollama (http://127.0.0.1:11434), free.

Same contract as ClaudeClient: the answer is constrained to the output model's JSON schema
(Ollama `format`), validated with Pydantic, and retried once with the problems found by
`check` quoted to the model. Calls are logged at 0 $ with their token counts.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

import httpx
from pydantic import ValidationError

from animstudio.core.config import AppConfig
from animstudio.core.costs import CostLog
from animstudio.core.gpu_queue import gpu_job
from animstudio.core.schemas import CostEntry
from animstudio.llm.base import Check, LLMError, T
from animstudio.providers.local_comfy import free_comfyui


def installed_models(cfg: AppConfig) -> list[str]:
    """Models pulled in Ollama (empty when Ollama does not answer)."""
    try:
        r = httpx.get(f"{cfg.llm.ollama_url.rstrip('/')}/api/tags", timeout=2.0)
        r.raise_for_status()
    except httpx.HTTPError:
        return []
    names = [m["name"] for m in r.json().get("models", [])]
    return sorted(n.removesuffix(":latest") for n in names)


def _runner_vram() -> int:
    """Bytes of GPU memory held by Ollama's runners (llama-server, ollama)."""
    out = subprocess.run(["nvidia-smi", "--query-compute-apps=process_name,used_memory", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=10).stdout
    return sum(int(mem) * 2**20 for name, mem in (row.rsplit(",", 1) for row in out.strip().splitlines() if "," in row)
               if "llama" in name or "ollama" in name)


def _text(content: str | list[dict]) -> str:
    if isinstance(content, str):
        return content
    return "\n\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def _images(content: str | list[dict]) -> list[str]:
    """Base64 images of the message (blocks {"type": "image", "source": {"data": ...}}), for a vision model."""
    if isinstance(content, str):
        return []
    return [b["source"]["data"] for b in content if b.get("type") == "image"]


# What the agent calls are, for the GPU queue panel
PURPOSES = {"analyze": "analyse", "bible": "bible", "hooks": "accroches", "breakdown": "découpage", "direct": "metteur en scène",
            "follow_story": "prompts qui suivent la scène", "stage_from_image": "mouvement adapté à l'image",
            "clip_look": "coup d'œil sur un plan", "scene_prompts": "prompts des personnages", "song": "parolier",
            "voice_respell": "prononciation des répliques"}


ATTEMPTS = 4          # one answer and up to three corrections


class OllamaClient:
    name = "ollama"

    def __init__(self, cfg: AppConfig, costs: CostLog, transport: httpx.BaseTransport | None = None):
        self.cfg = cfg
        self.costs = costs
        self.http = httpx.Client(base_url=cfg.llm.ollama_url.rstrip("/"), timeout=900, transport=transport)
        self._free_gpu = transport is None       # tests: no call to a real ComfyUI

    def _chat(self, messages: list[dict], schema: dict) -> dict:
        llm = self.cfg.llm
        if self._free_gpu:                      # the GPU is shared with ComfyUI: the queue gave it to us
            free_comfyui(self.cfg.comfyui.url)
            self._back_on_gpu()
        body = {"model": llm.model, "messages": messages, "format": schema, "stream": False,
                "options": {"num_ctx": llm.num_ctx, "num_predict": llm.max_tokens}}
        try:
            r = self.http.post("/api/chat", json=body)
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama injoignable ({llm.ollama_url}) : lance-le (systemctl start ollama)") from e
        if r.status_code == 404:
            raise LLMError(f"modèle {llm.model} absent d'Ollama : ollama pull {llm.model}")
        if r.status_code >= 400:
            raise LLMError(f"Ollama : HTTP {r.status_code} {r.text[:300]}")
        return r.json()

    def _back_on_gpu(self) -> None:
        """A model Ollama loaded while the GPU was busy stays in RAM, run by the processor: Gemma 4 31B then took
        minutes per answer instead of seconds (16 Dec 2026, loaded during a clip). Unloaded, it comes back on the
        GPU that was just freed at the next request."""
        try:
            loaded = self.http.get("/api/ps", timeout=5).json().get("models", [])
            if not loaded:
                return
            # /api/ps gives 1 to 2 GB for Gemma 4 31B, "all on the GPU", wherever it runs: what the card holds
            # for Ollama's runner, against the models' size on disk, tells
            disk = {m["name"]: m.get("size", 0) for m in self.http.get("/api/tags", timeout=5).json().get("models", [])}
            need = sum(disk.get(m["name"], 0) for m in loaded)
            if need and _runner_vram() < 0.8 * need:
                for m in loaded:
                    self.http.post("/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=30)
        except (httpx.HTTPError, ValueError, OSError, subprocess.SubprocessError):
            pass

    def _log(self, resp: dict, purpose: str, project_id: str | None) -> None:
        tin, tout = resp.get("prompt_eval_count", 0), resp.get("eval_count", 0)
        self.costs.record(CostEntry(
            project_id=project_id, step=f"llm:{purpose}", provider="ollama", model=self.cfg.llm.model,
            units=tin + tout, unit_label="tokens", usd=0.0, estimated=False,
            note=f"in={tin} out={tout} {resp.get('total_duration', 0) / 1e9:.0f} s",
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
        schema = output_model.model_json_schema()
        # The schema is enforced by Ollama; repeating it in the prompt helps the model fill it well.
        system = (f"{system}\n\nRéponds uniquement avec un objet JSON conforme à ce schéma :\n"
                  f"{json.dumps(schema, ensure_ascii=False)}")
        first: dict = {"role": "user", "content": _text(user)}
        if _images(user):
            first["images"] = _images(user)
        messages: list[dict] = [{"role": "system", "content": system}, first]
        with gpu_job(f"Agent : {PURPOSES.get(purpose, purpose)}", project_id) if self._free_gpu else nullcontext():
            return self._ask(messages, schema, output_model, purpose, project_id, check)

    def _ask(self, messages, schema, output_model, purpose, project_id, check):
        start = messages[:2]                      # system and request: each correction round replaces the last one
        for attempt in range(1, ATTEMPTS + 1):
            resp = self._chat(messages, schema)
            self._log(resp, purpose, project_id)
            content = resp.get("message", {}).get("content", "")
            if resp.get("done_reason") == "length":
                raise LLMError("réponse tronquée (max_tokens atteint) : augmente llm.max_tokens")
            try:
                value = output_model.model_validate_json(content)
            except ValidationError as e:
                if attempt == ATTEMPTS:
                    raise LLMError(f"réponse JSON invalide après {ATTEMPTS - 1} relances : {e}") from e
                problems = [f"Ta réponse ne respectait pas le format demandé : {e}. Renvoie un JSON conforme."]
            else:
                problems = check(value) if check else []
                if not problems:
                    return value
                if attempt == ATTEMPTS:
                    raise LLMError(f"réponse incohérente après {ATTEMPTS - 1} relances : " + " ; ".join(problems))
            messages = [*start, {"role": "assistant", "content": content},
                        {"role": "user", "content": "Corrige ta réponse. Problèmes relevés :\n- " + "\n- ".join(problems)}]
        raise LLMError("unreachable")
