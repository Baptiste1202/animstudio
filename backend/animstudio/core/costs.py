"""Cost log: one row per paid call (Claude, image, video, TTS, lip-sync, SFX...).

The cost comes, in order of preference, from `output.cost` returned by RunPod public
endpoints, from executionTime x GPU price for self-hosted endpoints, or from the unit
price in config.yaml (then `estimated` is True). Claude calls are priced from tokens.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from animstudio.core.config import LLMPrice
from animstudio.core.db import CostRow
from animstudio.core.schemas import CostEntry


class CostLog:
    def __init__(self, sessions: sessionmaker):
        self.sessions = sessions

    def record(self, entry: CostEntry) -> CostEntry:
        with self.sessions() as s, s.begin():
            row = CostRow(**entry.model_dump(exclude={"id"}))
            s.add(row)
            s.flush()
            entry.id = row.id
        return entry

    def entries(self, project_id: str | None = None) -> list[CostEntry]:
        with self.sessions() as s:
            q = select(CostRow).order_by(CostRow.at)
            if project_id:
                q = q.where(CostRow.project_id == project_id)
            return [CostEntry.model_validate(r, from_attributes=True) for r in s.scalars(q).all()]

    def total(self, project_id: str | None = None) -> float:
        return round(sum(e.usd for e in self.entries(project_id)), 6)

    def summary(self, project_id: str | None = None) -> dict:
        entries = self.entries(project_id)
        by: dict[str, dict[str, float]] = {k: defaultdict(float) for k in ("project", "step", "provider", "model", "video_model", "day")}
        for e in entries:
            by["project"][e.project_id or "(hors projet)"] += e.usd
            by["step"][e.step.split(":")[0]] += e.usd
            by["provider"][e.provider] += e.usd
            by["model"][e.model] += e.usd
            if e.step == "video":
                by["video_model"][e.provider] += e.usd
            by["day"][e.at.date().isoformat()] += e.usd
        return {
            "total_usd": round(sum(e.usd for e in entries), 6),
            "count": len(entries),
            **{f"by_{k}": {kk: round(vv, 6) for kk, vv in sorted(v.items())} for k, v in by.items()},
        }

    def to_csv(self, project_id: str | None = None) -> str:
        buf = io.StringIO()
        fields = ["at", "project_id", "scene_id", "step", "provider", "model", "units", "unit_label",
                  "usd", "estimated", "request_id", "note"]
        w = csv.DictWriter(buf, fieldnames=fields, delimiter=";")
        w.writeheader()
        for e in self.entries(project_id):
            row = e.model_dump(mode="json", include=set(fields))
            w.writerow(row)
        return buf.getvalue()


def claude_cost(prices: dict[str, LLMPrice], model: str, usage) -> float:
    """Price of one Messages API call from its `usage` (cache writes priced as input)."""
    price = prices.get(model)
    if price is None:
        return 0.0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    uncached = getattr(usage, "input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    usd = (uncached * price.input + cache_write * price.input * 1.25
           + cache_read * price.cache_read + out * price.output) / 1_000_000
    return round(usd, 6)


def gpu_cost(execution_ms: float, delay_ms: float, usd_per_hour: float, include_delay: bool = True) -> float:
    """Self-hosted endpoint: billed from model loading to scale-down. delayTime includes the
    cold start (billed) and the queue wait (not billed): counting it gives an upper bound."""
    seconds = (execution_ms + (delay_ms if include_delay else 0)) / 1000
    return round(seconds / 3600 * usd_per_hour, 6)
