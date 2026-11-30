"""Async client for the RunPod job API (public endpoints and self-hosted serverless).

POST /v2/<endpoint>/run {"input": ...} -> job id, then GET /status/<id> until a terminal
status. Polling is fast (1 s by default): a self-hosted endpoint scales down 2 s after
its last job, so the next chained job must be sent right away. Output URLs of public
endpoints expire after 7 days: callers download them immediately.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable

import httpx

from animstudio.providers.base import GenerationFailed

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}


class RunpodClient:
    def __init__(self, api_key: str, base_url: str = "https://api.runpod.ai/v2", poll_interval_s: float = 1.0,
                 request_limit_mb: float = 9.5, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.poll_interval_s = poll_interval_s
        self.request_limit = int(request_limit_mb * 1_000_000)
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._transport = transport

    def _client(self, timeout: float = 60) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self._transport)

    async def run(self, endpoint_id: str, payload: dict) -> str:
        body = json.dumps({"input": payload})
        if len(body) > self.request_limit:
            raise GenerationFailed(f"requête trop lourde pour RunPod ({len(body) / 1e6:.1f} Mo, max 10) : "
                                   "réduis les images envoyées")
        async with self._client() as c:
            try:
                r = await c.post(f"{self.base_url}/{endpoint_id}/run", content=body,
                                 headers={**self._headers, "Content-Type": "application/json"})
            except httpx.HTTPError as e:
                raise GenerationFailed(f"RunPod injoignable ({endpoint_id}) : {e}") from e
        if r.status_code == 402:
            raise GenerationFailed(f"RunPod a refusé le job sur {endpoint_id} pour solde insuffisant "
                                   f"(HTTP 402 à {time.strftime('%H:%M:%S')}, réponse : {r.text[:200]})")
        if r.status_code >= 400:
            raise GenerationFailed(f"RunPod a refusé le job ({endpoint_id}) : HTTP {r.status_code} {r.text[:300]}")
        data = r.json()
        if "id" not in data:
            raise GenerationFailed(f"réponse RunPod inattendue ({endpoint_id}) : {str(data)[:300]}")
        return data["id"]

    async def status(self, endpoint_id: str, job_id: str) -> dict:
        async with self._client() as c:
            try:
                r = await c.get(f"{self.base_url}/{endpoint_id}/status/{job_id}", headers=self._headers)
            except httpx.HTTPError as e:
                raise GenerationFailed(f"RunPod injoignable ({endpoint_id}) : {e}") from e
        if r.status_code >= 400:
            raise GenerationFailed(f"statut du job illisible ({endpoint_id}) : HTTP {r.status_code} {r.text[:300]}")
        return r.json()

    async def cancel(self, endpoint_id: str, job_id: str) -> None:
        async with self._client() as c:
            await c.post(f"{self.base_url}/{endpoint_id}/cancel/{job_id}", headers=self._headers)

    async def wait(self, endpoint_id: str, job_id: str, timeout_s: float = 1800,
                   on_status: Callable[[dict], None] | None = None) -> dict:
        deadline = time.monotonic() + timeout_s
        while True:
            data = await self.status(endpoint_id, job_id)
            if on_status:
                on_status(data)
            st = data.get("status")
            if st in TERMINAL:
                if st != "COMPLETED":
                    detail = data.get("error") or data.get("output") or ""
                    raise GenerationFailed(f"job {endpoint_id} {st} : {str(detail)[:500]}")
                out = data.get("output")
                if isinstance(out, dict) and out.get("error"):
                    raise GenerationFailed(f"job {endpoint_id} en erreur : {str(out['error'])[:500]}")
                return data
            if time.monotonic() > deadline:
                await self.cancel(endpoint_id, job_id)
                raise GenerationFailed(f"job {endpoint_id} sans résultat après {timeout_s:.0f} s (annulé)")
            await asyncio.sleep(self.poll_interval_s)

    async def run_and_wait(self, endpoint_id: str, payload: dict, timeout_s: float = 1800) -> dict:
        job_id = await self.run(endpoint_id, payload)
        return await self.wait(endpoint_id, job_id, timeout_s)

    async def download(self, url: str) -> bytes:
        async with self._client(timeout=300) as c:
            try:
                r = await c.get(url, follow_redirects=True)
            except httpx.HTTPError as e:
                raise GenerationFailed(f"téléchargement impossible : {e}") from e
        if r.status_code >= 400:
            raise GenerationFailed(f"téléchargement impossible : HTTP {r.status_code}")
        return r.content


def output_url(output) -> str | None:
    """URL of the produced file in a public endpoint's `output` (the key varies by model)."""
    if isinstance(output, str) and output.startswith("http"):
        return output
    if isinstance(output, list):
        for item in output:
            url = output_url(item)
            if url:
                return url
        return None
    if isinstance(output, dict):
        for key in ("result", "video_url", "image_url", "audio_url", "url", "output"):
            url = output_url(output.get(key))
            if url:
                return url
    return None


def output_cost(output) -> float | None:
    if isinstance(output, dict) and isinstance(output.get("cost"), (int, float)):
        return float(output["cost"])
    if isinstance(output, list):
        for item in output:
            c = output_cost(item)
            if c is not None:
                return c
    return None
