"""ComfyUI running on this PC (http://127.0.0.1:8188), free.

Same interface as RunpodClient.run_and_wait with a worker-comfyui payload ({"workflow", "images":
[{name, image (base64)}]}), and an answer shaped like the worker's ({"output": {"images": [{filename,
type: "base64", data}]}, "executionTime", "delayTime"}), so the ComfyUI providers and their graphs
do not change: only the client does.

ComfyUI API: POST /upload/image (input files), POST /prompt (queue the graph), GET /history/<id>
(outputs once done), GET /view (download an output).
"""

from __future__ import annotations

import asyncio
import base64
import time
import uuid

import httpx

from animstudio.core.gpu_queue import gpu_job_async

from animstudio.providers.base import GenerationFailed

POLL_S = 1.0


def unreachable_reason(url: str) -> str | None:
    """None when ComfyUI answers, else why it cannot be used (shown in the model menus)."""
    try:
        r = httpx.get(f"{url.rstrip('/')}/system_stats", timeout=1.0)
        r.raise_for_status()
    except httpx.HTTPError:
        return f"ComfyUI ne répond pas sur {url} : lance-le (~/ComfyUI)"
    return None


async def unload_ollama(ollama_url: str | None) -> None:
    """The GPU is shared: the local LLM (~20 GB while loaded) is unloaded before a ComfyUI graph."""
    if not ollama_url:
        return
    base = ollama_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            for m in (await c.get(f"{base}/api/ps")).json().get("models", []):
                await c.post(f"{base}/api/generate", json={"model": m["name"], "keep_alive": 0})
            # An answer being written keeps the model loaded until it ends: wait for it (2 min at most)
            deadline = time.monotonic() + 120
            while (await c.get(f"{base}/api/ps")).json().get("models") and time.monotonic() < deadline:
                await asyncio.sleep(1)
    except (httpx.HTTPError, ValueError):
        pass                                    # Ollama not running: nothing to free


def comfyui_jobs(url: str) -> int:
    """Graphs running or waiting in ComfyUI (0 when it is not running)."""
    try:
        q = httpx.get(f"{url.rstrip('/')}/queue", timeout=2).json()
    except (httpx.HTTPError, ValueError):
        return 0
    return len(q.get("queue_running", [])) + len(q.get("queue_pending", []))


def free_comfyui(url: str, need_gb: float = 21, wait_s: float = 20) -> None:
    """Before a local LLM call: ComfyUI keeps its last models on the GPU, ask it to let them go and
    wait until it did (it frees them between two jobs, not at once)."""
    base = url.rstrip("/")
    try:
        httpx.post(f"{base}/free", json={"unload_models": True, "free_memory": True}, timeout=5)
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            dev = httpx.get(f"{base}/system_stats", timeout=2).json()["devices"][0]
            if dev.get("vram_free", 0) >= need_gb * 2**30 or dev.get("vram_total", 0) < need_gb * 2**30:
                return
            time.sleep(0.5)
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        pass                                    # ComfyUI not running: nothing to free


class LocalComfyClient:
    def __init__(self, url: str, transport: httpx.AsyncBaseTransport | None = None, ollama_url: str | None = None):
        self.url = url.rstrip("/")
        self._transport = transport
        self.ollama_url = None if transport else ollama_url   # tests: no call to a real Ollama
        self.client_id = uuid.uuid4().hex

    def _client(self, timeout: float = 60) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.url, timeout=timeout, transport=self._transport)

    async def _upload(self, c: httpx.AsyncClient, name: str, data: bytes) -> None:
        r = await c.post("/upload/image", files={"image": (name, data)}, data={"overwrite": "true", "type": "input"})
        if r.status_code >= 400:
            raise GenerationFailed(f"ComfyUI a refusé le fichier {name} : HTTP {r.status_code} {r.text[:200]}")

    async def _queue(self, c: httpx.AsyncClient, workflow: dict) -> str:
        r = await c.post("/prompt", json={"prompt": workflow, "client_id": self.client_id})
        if r.status_code >= 400:
            raise GenerationFailed(f"ComfyUI a refusé le graphe : HTTP {r.status_code} {r.text[:500]}")
        data = r.json()
        if data.get("node_errors"):
            raise GenerationFailed(f"graphe ComfyUI invalide : {str(data['node_errors'])[:500]}")
        return data["prompt_id"]

    async def _wait(self, c: httpx.AsyncClient, prompt_id: str, timeout_s: float) -> dict:
        deadline = time.monotonic() + timeout_s
        while True:
            r = await c.get(f"/history/{prompt_id}")
            entry = r.json().get(prompt_id) if r.status_code == 200 else None
            if entry:
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    kinds = {m[0]: m[1] for m in status.get("messages", []) if m}
                    if "execution_interrupted" in kinds:
                        raise GenerationFailed("ComfyUI : génération interrompue (file vidée ou ComfyUI arrêté) : relance")
                    err = kinds.get("execution_error")
                    detail = err.get("exception_message", "") if err else str(status)[:300]
                    raise GenerationFailed(f"ComfyUI : échec du graphe : {detail.strip()[:500]}")
                if status.get("completed", True):
                    return entry
            if time.monotonic() > deadline:
                await c.post("/interrupt")
                raise GenerationFailed(f"ComfyUI sans résultat après {timeout_s:.0f} s (interrompu)")
            await asyncio.sleep(POLL_S)

    async def run_and_wait(self, endpoint_id: str | None, payload: dict, timeout_s: float = 1800) -> dict:
        """endpoint_id is ignored (kept for the RunpodClient interface)."""
        async with gpu_job_async("Image ou vidéo (ComfyUI)"):
            return await self._run_and_wait(payload, timeout_s)

    async def _run_and_wait(self, payload: dict, timeout_s: float) -> dict:
        started = time.monotonic()
        await unload_ollama(self.ollama_url)
        async with self._client() as c:
            try:
                for img in payload.get("images", []):
                    await self._upload(c, img["name"], base64.b64decode(img["image"]))
                prompt_id = await self._queue(c, payload["workflow"])
                entry = await self._wait(c, prompt_id, timeout_s)
                files = []
                for node in entry.get("outputs", {}).values():
                    for items in node.values():
                        if not isinstance(items, list):
                            continue
                        for item in items:
                            if isinstance(item, dict) and item.get("filename"):
                                r = await c.get("/view", params={"filename": item["filename"],
                                                                 "subfolder": item.get("subfolder", ""),
                                                                 "type": item.get("type", "output")}, timeout=300)
                                r.raise_for_status()
                                files.append({"filename": item["filename"], "type": "base64",
                                              "data": base64.b64encode(r.content).decode("ascii")})
            except httpx.HTTPError as e:
                raise GenerationFailed(f"ComfyUI injoignable sur {self.url} : {e}") from e
        texts = [t for node in entry.get("outputs", {}).values() for t in node.get("text", []) if isinstance(t, str)]
        return {"id": prompt_id, "status": "COMPLETED", "output": {"images": files, "texts": texts},
                "executionTime": round((time.monotonic() - started) * 1000), "delayTime": 0}
