"""What the director hears in the episode's song before cutting it into shots (music mode).

The chosen version becomes a timeline of moments: each sung line (who sings it, when, its section and the picture
the lyricist imagined), and each stretch without words (intro, solo, break, a pause the composer made) that a shot
has to fill with something that moves the story on. Every moment gets its energy, measured on the audio: how loud
it is against the rest of the song, whether it rises, whether it bursts in (a drop after a quieter moment), which
is where the clip can be spectacular.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from animstudio.pipeline.music import Song, _norm, ace_lyrics, fit_bars

RATE = 8000             # mono samples per second, enough for a loudness curve
STEP_S = 0.25           # one loudness value per quarter second
GAP_S = 1.5             # a pause between two lines shorter than this stays in the shot of the line before
MAX_BARE_S = 5.0        # a longer moment without words is shot in several parts (one action each)


def loudness(audio: Path) -> np.ndarray:
    """RMS level in dB, one value per STEP_S, of the whole file."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    n = int(RATE * STEP_S)
    frames = x[: len(x) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-6)


def _level(curve: np.ndarray, a: float, b: float) -> tuple[float, float]:
    """Mean level of [a, b] and its rise (end third minus start third), in dB."""
    part = curve[int(a / STEP_S): max(int(a / STEP_S) + 1, int(b / STEP_S))]
    if not len(part):
        return float(curve.mean()), 0.0
    third = max(1, len(part) // 3)
    return float(part.mean()), float(part[-third:].mean() - part[:third].mean())


def _singer_slug(singer: str, names: dict[str, str]) -> str:
    """A placed line's singer is a character slug, or its display name in older versions."""
    by_name = {_norm(n): s for s, n in names.items()}
    return singer if singer in names else by_name.get(_norm(singer), singer)


def timeline(song: Song | None, info: dict, audio: Path, names: dict[str, str]) -> list[dict]:
    """The moments of a cut version (its json `info`: the placed lines, its length), in order, covering it all.
    `song` is the one the version sang (its sections and pictures), None when unknown: the lines only."""
    sections = song.sections if song else []
    flat = [(k, s, l) for k, s in enumerate(sections) for l in s.lines]     # sung line -> its section
    total = float(info["seconds"])
    lines = [{**x, "end": min(x["end"], total)} for x in sorted(info.get("lines", []), key=lambda x: x["start"])
             if x["start"] < total - 0.3]                   # never past the version's end (cut at a minute)
    moments: list[dict] = []
    used: set[int] = set()              # instrumental sections whose picture is already shot

    def section_of(i: int | None) -> int | None:
        return flat[i][0] if i is not None and i < len(flat) else None

    def bare(a: float, b: float, prev: int | None, nxt: int | None) -> None:
        """Moments without words in [a, b], between the lines prev and nxt (indexes in the song, None at an end):
        an instrumental section of the song between them gives its kind and its picture."""
        lo, hi = section_of(prev), section_of(nxt)
        start, stop = (lo + 1 if lo is not None else 0), (hi if hi is not None else len(sections))
        found = [k for k in range(start, stop) if not sections[k].lines]
        if not found:
            # The composer does not follow the written structure: it plays its solo elsewhere, or stops in the
            # middle of a verse (Le Boulet, 17 Dec 2026: two pauses of 13 and 27 s where the lyrics had none, while
            # the solo and the break were never played). The instrumental pictures not shot yet go there: the
            # next one in the song, else the last one before.
            left = [k for k, s in enumerate(sections) if not s.lines and s.picture and k not in used]
            after = [k for k in left if k >= start]
            found = after[:1] or left[-1:]
        used.update(found)
        kind = "intro" if prev is None else "fin" if nxt is None else "pause"
        parts = max(1, int(np.ceil((b - a) / MAX_BARE_S)))
        for p in range(parts):
            # several instrumental sections in one stretch: its parts share them out, in order
            section = sections[found[p * len(found) // parts]] if found else None
            moments.append({"start": round(a + (b - a) * p / parts, 2), "end": round(a + (b - a) * (p + 1) / parts, 2),
                            "kind": section.kind if section and nxt is not None else kind, "sung": False, "singer": "",
                            "text": "", "lines": [],
                            "picture": section.picture if section else "", "part": f"{p + 1}/{parts}" if parts > 1 else ""})

    t, prev = 0.0, None
    for x in lines:
        start = x["start"]
        if start - t >= GAP_S:
            bare(t, start, prev, x["i"])
        elif moments:
            moments[-1]["end"] = round(start, 2)                   # a short pause stays with the line before
        else:
            start = 0.0                                            # the voice comes in at once: the shot starts at 0
        _, section, line = flat[x["i"]] if x["i"] < len(flat) else (None, None, None)
        singer = _singer_slug(x.get("singer") or (line.singer if line else ""), names)
        text = x.get("text") or (line.text if line else "")
        moments.append({"start": round(start, 2), "end": round(x["end"], 2), "kind": section.kind if section else "",
                        "sung": True, "singer": singer, "text": text, "lines": [{"singer": singer, "text": text}],
                        "picture": section.picture if section else "", "part": ""})
        t, prev = x["end"], x["i"]
    if total - t >= GAP_S:
        bare(t, total, prev, None)
    elif moments:
        moments[-1]["end"] = round(total, 2)
    return energize(moments, audio)


def recut(base: list[dict], cuts: list[float], audio: Path) -> list[dict]:
    """The moments as the author cut them by hand (step Découpage): `cuts` are the start times of the moments.
    Each one sings the lines of the automatic timeline `base` it overlaps (half a line, or half a second, at
    least: a line cut in two is sung in both), its kind and picture are its first line's, else the moment without
    words it overlaps most."""
    total = base[-1]["end"] if base else 0.0
    starts = sorted({round(min(max(float(x), 0.0), total), 2) for x in cuts} | {0.0})
    starts = [x for x in starts if x < total - 0.3]
    moments = []
    for a, b in zip(starts, starts[1:] + [total]):
        def over(m: dict) -> float:
            return min(b, m["end"]) - max(a, m["start"])
        sung = [m for m in base if m["sung"] and over(m) >= min(0.5, (m["end"] - m["start"]) / 2)]
        first = sung[0] if sung else max(base, key=over)
        lines = [ln for m in sung for ln in m.get("lines") or [{"singer": m["singer"], "text": m["text"]}]]
        moments.append({"start": a, "end": round(b, 2), "kind": first["kind"], "sung": bool(sung),
                        "singer": lines[0]["singer"] if lines else "", "text": " ".join(ln["text"] for ln in lines),
                        "lines": lines, "picture": first["picture"], "part": ""})
    return energize(moments, audio)


def energize(moments: list[dict], audio: Path) -> list[dict]:
    """Each moment's length and the energy of its music, measured on the audio."""
    curve = loudness(audio)
    levels = [_level(curve, m["start"], m["end"]) for m in moments]
    mean = float(np.mean([v for v, _ in levels])) if levels else 0.0
    top = sorted((v for v, _ in levels), reverse=True)[: max(1, len(levels) // 7)] if levels else []
    for i, (m, (v, rise)) in enumerate(zip(moments, levels)):
        m["duration"] = round(m["end"] - m["start"], 2)
        m["energy_db"] = round(v - mean, 1)
        m["energy"] = ("pic" if top and v >= top[-1] and v - mean > 1.5 else "fort" if v - mean > 1.5 else
                       "calme" if v - mean < -3 else "moyen")
        m["rise"] = "montée" if rise > 3 else "retombée" if rise < -3 else ""
        m["burst"] = i > 0 and v - levels[i - 1][0] > 4             # it bursts in after a quieter moment
    return moments


def describe(moments: list[dict], names: dict[str, str]) -> str:
    """The timeline as the director reads it, one moment per row."""
    rows = []
    for n, m in enumerate(moments, 1):
        sung = m.get("lines") or [{"singer": m["singer"], "text": m["text"]}]
        what = (" puis ".join(f"{names.get(x['singer'], x['singer'])} chante « {x['text']} »" for x in sung) if m["sung"]
                else f"sans paroles ({m['kind']}{' ' + m['part'] if m['part'] else ''})")
        feel = m["energy"] + (f", {m['rise']}" if m["rise"] else "") + (", explosion" if m["burst"] else "")
        rows.append(f"{n}. {m['start']:.1f}–{m['end']:.1f} s ({m['duration']:.1f} s) · {what} · énergie {feel}"
                    + (f" · image prévue : {m['picture']}" if m["picture"] else ""))
    return "\n".join(rows)


def version_song(info: dict, current: Song | None) -> Song | None:
    """The song a version sang: kept in its json since 17 Dec 2026; for an older one, the current lyrics if they
    are still the ones it sang (else its sections and pictures are unknown)."""
    if info.get("song"):
        return Song.model_validate(info["song"])
    if current and info.get("lyrics") == ace_lyrics(fit_bars(current.model_copy(deep=True)), {}):
        return current
    return None
