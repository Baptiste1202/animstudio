"""Keep our serverless GPU warm while the author works, and switch it off when they stop.

Every worker start reloads ~40 GB of weights from the network volume (a 1 to 3 min "cold start",
billed). The author only works in sessions: switching the session on keeps `gpu_session_workers`
machines warm (endpoint workers.min, two by default so that two jobs run side by side), billed per
second while on; switched off by hand, or after `auto_off_min` minutes without any generation in
case they forget.

Safety: when AnimStudio starts, a session left on by a crash is switched off.
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from animstudio.core.config import AppConfig

log = logging.getLogger(__name__)
REST = "https://rest.runpod.io/v2"

_last_activity = time.time()


def touch() -> None:
    """A generation was sent to or came back from the endpoint (called by the providers)."""
    global _last_activity
    _last_activity = time.time()


class GpuSession:
    def __init__(self, cfg: AppConfig, runpod_key: str | None, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self.endpoint_id = cfg.runpod.gpu_endpoint_id
        self.key = runpod_key
        self.transport = transport
        self.on = False
        self.started_at: float | None = None
        self._watchdog: asyncio.Task | None = None
        self._simulated = cfg.mock or not runpod_key or not self.endpoint_id

    @property
    def auto_off_s(self) -> float:
        return self.cfg.runpod.gpu_auto_off_min * 60

    async def _rest(self, method: str, path: str, body: dict | None = None) -> dict:
        async with httpx.AsyncClient(timeout=30, transport=self.transport) as c:
            r = await c.request(method, f"{REST}{path}", json=body, headers={"Authorization": f"Bearer {self.key}"})
        if r.status_code >= 400:
            raise RuntimeError(f"RunPod a refusé ({r.status_code}) : {r.text[:300]}")
        return r.json() if r.content else {}

    async def _set_workers(self, **workers) -> None:
        if not self._simulated:
            await self._rest("PATCH", f"/endpoints/{self.endpoint_id}", {"workers": workers})

    async def start(self) -> None:
        await self._set_workers(min=self.cfg.runpod.gpu_session_workers)
        self.on, self.started_at = True, time.time()
        touch()
        if self._watchdog is None or self._watchdog.done():
            self._watchdog = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        await self._set_workers(min=0)
        self.on, self.started_at = False, None

    async def sync(self) -> None:
        """At startup: read the endpoint and switch off a session left on by a crash."""
        if self._simulated:
            return
        try:
            ep = await self._rest("GET", f"/endpoints/{self.endpoint_id}")
            if ep.get("workers", {}).get("min", 0) > 0:
                log.warning("GPU session left on: switching it off")
                await self.stop()
        except Exception as e:                      # noqa: BLE001 - never block the app start
            log.warning("GPU session sync failed: %s", e)

    async def check_idle(self) -> bool:
        """Switch the session off after auto_off_min without generation; True when it did."""
        if self.on and time.time() - _last_activity > self.auto_off_s:
            log.info("GPU session idle for %s min: switching off", self.cfg.runpod.gpu_auto_off_min)
            await self.stop()
            return True
        return False

    async def _watch(self) -> None:
        while self.on:
            await asyncio.sleep(30)
            try:
                await self.check_idle()
            except Exception as e:                  # noqa: BLE001 - retried at the next tick
                log.warning("GPU session stop failed: %s", e)

    async def status(self) -> dict:
        workers = {}
        if not self._simulated:
            try:
                async with httpx.AsyncClient(timeout=15, transport=self.transport) as c:
                    r = await c.get(f"{self.cfg.runpod.api_base}/{self.endpoint_id}/health",
                                    headers={"Authorization": f"Bearer {self.key}"})
                workers = r.json().get("workers", {}) if r.status_code == 200 else {}
            except Exception:                       # noqa: BLE001 - the status is informative only
                workers = {}
        busy = workers.get("running", 0)
        machines = self.cfg.runpod.gpu_session_workers
        ready = workers.get("ready", 0) + workers.get("idle", 0)
        if busy:
            state = "busy"
        elif ready and self.on:
            state = "ready"
        elif self.on:
            state = "starting"
        else:
            state = "off"
        left = max(0.0, self.auto_off_s - (time.time() - _last_activity)) if self.on else None
        return {"state": state, "on": self.on, "simulated": self._simulated, "endpoint_id": self.endpoint_id,
                "since_s": round(time.time() - self.started_at) if self.started_at else None,
                "auto_off_in_s": round(left) if left is not None else None,
                "auto_off_min": self.cfg.runpod.gpu_auto_off_min, "machines": machines,
                "usd_per_hour": [round(r * machines, 2) for r in self.cfg.runpod.gpu_usd_per_hour],
                "ready_machines": ready + busy, "workers": workers}
