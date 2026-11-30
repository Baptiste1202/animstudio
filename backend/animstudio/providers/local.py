"""Workers run on this PC with Docker instead of RunPod: free, no deployment.

voice_tools_docker: the workers/voice_tools image (Demucs + Chatterbox VC), run once per job with
workers/voice_tools/cli.py, which calls the same handler as the serverless worker. Uses the NVIDIA
GPU when Docker can reach it (about 1 min 40 s for a 6 s clip on an RTX 3050 Ti, models loaded
each time), else the CPU (slower).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from animstudio.core.config import AppConfig, ProviderConfig
from animstudio.core.storage import LocalStorage
from animstudio.providers.base import GenerationFailed, GenerationResult, ProviderStatus

TOOLS = Path(__file__).resolve().parents[3] / "workers" / "voice_tools"


def docker_missing_reason() -> str | None:
    return None if shutil.which("docker") else "Docker introuvable sur ce PC (installe et lance Docker Desktop)"


class LocalVoiceTools:
    def __init__(self, provider_id: str, category: str, cfg: ProviderConfig, storage: LocalStorage,
                 runpod_key: str | None = None, app_cfg: AppConfig | None = None):
        self.id, self.category, self.cfg, self.storage = provider_id, category, cfg, storage
        self.label = cfg.label
        self.image = cfg.params.get("image", "animstudio-voice-tools:dev")

    async def health(self) -> ProviderStatus:
        reason = docker_missing_reason()
        return ProviderStatus(id=self.id, category=self.category, label=self.label, available=reason is None,
                              reason=reason)

    def estimate_cost(self, duration_s: float) -> float:
        return 0.0

    def _docker(self, work: Path, args: list[str], gpu: bool) -> subprocess.CompletedProcess:
        cmd = ["docker", "run", "--rm", *(["--gpus", "all"] if gpu else []),
               "-v", f"{work}:/data", "-v", f"{TOOLS}:/tools", self.image, "python", "/tools/cli.py", *args]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)

    async def _run(self, files: dict[str, str], args: list[str]) -> tuple[Path, dict]:
        """Copy the inputs (name -> storage key) to a work folder, run the CLI; returns the folder and
        the JSON line it printed."""
        work = self.storage.path(f"tmp/voice_tools/{uuid.uuid4().hex}")
        work.mkdir(parents=True)
        for name, key in files.items():
            shutil.copyfile(self.storage.path(key), work / name)
        proc = await asyncio.to_thread(self._docker, work, args, self.cfg.params.get("gpu", True))
        if proc.returncode != 0 and "gpu" in (proc.stderr or "").lower():
            proc = await asyncio.to_thread(self._docker, work, args, False)      # no GPU reachable: CPU
        if proc.returncode != 0:
            shutil.rmtree(work, ignore_errors=True)
            raise GenerationFailed(f"{self.label} : {(proc.stderr or proc.stdout).strip()[-400:]}")
        line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "{}")
        return work, json.loads(line)

    @staticmethod
    def _name(key: str, stem: str) -> str:
        return stem + (Path(key).suffix.lower() or ".bin")

    async def separate(self, source: str, vocals_key: str) -> GenerationResult:
        """The voice alone (Demucs) of a clip or an audio file, saved at vocals_key (.wav)."""
        started = time.monotonic()
        src = self._name(source, "source")
        work, info = await self._run({src: source}, ["separate", f"/data/{src}", "/data/out"])
        try:
            self.storage.write_bytes(vocals_key, (work / "out_vocals.wav").read_bytes())
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return GenerationResult(key=vocals_key, cost_usd=0.0, provider=self.id, model="htdemucs (local)",
                                units=info.get("seconds") or 0, unit_label="s audio",
                                seconds=round(time.monotonic() - started, 1))

    async def convert(self, source_audio: str, reference_audio: str, dest_key: str,
                      separate: bool = True) -> GenerationResult:
        """Same contract as the RunPod worker: dest_key gets the remix (converted voice + original
        background), <dest>.voice.wav the converted voice alone."""
        started = time.monotonic()
        src, ref = self._name(source_audio, "source"), self._name(reference_audio, "target")
        args = ["convert", f"/data/{src}", f"/data/{ref}", "/data/out", *([] if separate else ["--no-separate"])]
        work, info = await self._run({src: source_audio, ref: reference_audio}, args)
        try:
            self.storage.write_bytes(dest_key, (work / "out_mix.wav").read_bytes())
            self.storage.write_bytes(dest_key + ".voice.wav", (work / "out_voice.wav").read_bytes())
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return GenerationResult(key=dest_key, cost_usd=0.0, provider=self.id, model="chatterbox-vc+htdemucs (local)",
                                units=info.get("seconds") or 0, unit_label="s audio",
                                seconds=round(time.monotonic() - started, 1),
                                meta={"timings": info.get("timings"), "device": info.get("device")})
