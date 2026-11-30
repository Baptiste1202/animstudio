"""Work session on our serverless GPU: warm worker on/off, auto off, keep-warm delay."""

import asyncio
import json
import time

import httpx

from animstudio.core import gpu_session
from animstudio.core.gpu_session import GpuSession


def _session(cfg, calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url), json.loads(request.content) if request.content else None))
        if request.url.path.endswith("/health"):
            return httpx.Response(200, json={"workers": {"ready": 1, "running": 0}})
        return httpx.Response(200, json={"workers": {"min": 1, "idleTimeout": 2}})
    real = cfg.model_copy(update={"mock": False, "runpod": cfg.runpod.model_copy(update={"gpu_endpoint_id": "ep1"})})
    return GpuSession(real, "key", transport=httpx.MockTransport(handler))


def test_start_stop_keep_warm_and_crash_safety(cfg):
    calls = []
    s = _session(cfg, calls)

    async def scenario():
        await s.sync()                                  # left on (min 1) by a crash: switched off
        assert calls[-1][2] == {"workers": {"min": 0}}
        await s.start()
        assert calls[-1] == ("PATCH", "https://rest.runpod.io/v2/endpoints/ep1", {"workers": {"min": 2}})
        st = await s.status()
        assert st["state"] == "ready" and st["auto_off_in_s"] > 800 and st["machines"] == 2
        assert st["usd_per_hour"] == [2.68, 3.78]
        gpu_session.touch()
        assert not await s.check_idle() and s.on        # a generation just happened: stays on
        gpu_session._last_activity = time.time() - 16 * 60   # nothing for 16 min
        assert await s.check_idle()
        assert not s.on and calls[-1][2] == {"workers": {"min": 0}}
    asyncio.run(scenario())


def test_gpu_api_in_mock_mode(client):
    st = client.get("/api/gpu").json()
    assert st["state"] == "off" and st["simulated"]
    assert client.post("/api/gpu/start").json()["on"]
    assert not client.post("/api/gpu/stop").json()["on"]
