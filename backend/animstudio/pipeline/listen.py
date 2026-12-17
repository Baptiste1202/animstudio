"""What the director hears in the episode's song before cutting it into shots (music mode).

The chosen version becomes a timeline of moments: each sung line (who sings it, when, its section and the picture
the lyricist imagined), and each stretch without words (intro, solo, break, a pause the composer made) that a shot
has to fill with something that moves the story on. Every moment gets its energy, measured on the audio: how loud
it is against the rest of the song, whether it rises, whether it bursts in (a drop after a quieter moment), which
is where the clip can be spectacular.
"""

from __future__ import annotations

import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from animstudio.pipeline.music import Song, _norm, ace_lyrics, fit_bars

RATE = 8000             # mono samples per second, enough for a loudness curve
STEP_S = 0.25           # one loudness value per quarter second
GAP_S = 1.5             # a pause between two lines shorter than this stays in the shot of the line before
MAX_BARE_S = 5.0        # a longer moment without words is shot in several parts (one action each)
MATCH = 0.6             # share of a line's words heard in a row, to take them as that line sung again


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


def lines_in(words: list[list], flat: list, after: int | None) -> list[dict]:
    """The lines of the lyrics sung in `words` (Whisper's [word, start, end] of one stretch), in order: each is
    {"pick": indexes in `flat` ((section index, section, line) per sung line), "start", "end"}. Word by word, the
    line whose words match those coming next most closely, then the longest; on a tie, the line that comes next in
    the song after the previous one (a repeated chorus is the chorus's, not the verse that quotes it)."""
    joined: list[list] = []
    for w, s, e in words:                       # Whisper splits "j'assume" into "j" + "'assume"
        if joined and w.strip()[:1] in "'’" and w.strip():
            joined[-1] = [joined[-1][0] + w.strip(), joined[-1][1], e]
        else:
            joined.append([w, s, e])
    ws = [(_norm(w), s, e) for w, s, e in joined if _norm(w)]
    texts = [[_norm(x) for x in ln.text.split() if _norm(x)] for _, _, ln in flat]
    out, i, last = [], 0, after
    while i < len(ws):
        best = None
        for k, line in enumerate(texts):
            for size in range(max(1, len(line) - 1), len(line) + 2):
                if i + size > len(ws):
                    break
                found = sum(b.size for b in SequenceMatcher(None, [x[0] for x in ws[i:i + size]], line,
                                                            autojunk=False).get_matching_blocks())
                score = found / max(len(line), size)
                if score < MATCH or found < 2:
                    continue
                near = (k - last - 1) % len(flat) if last is not None else k
                key = (round(score, 1), found, -near)    # the closest match first, then the longest
                if best is None or key > best[0]:
                    best = (key, k, size)
        if best is None:
            i += 1
            continue
        _, k, size = best
        pick = [k]
        # a one-word line after it, heard a little off ("administrative" as "innovative")
        if (k + 1 < len(texts) and len(texts[k + 1]) == 1 and i + size < len(ws)
                and SequenceMatcher(None, ws[i + size][0], texts[k + 1][0]).ratio() >= 0.5):
            pick.append(k + 1)
            size += 1
        start, end = ws[i][1], ws[i + size - 1][2]
        if end - start <= 1.5 * size + 1:          # not one word stretched over a solo (Whisper on music)
            out.append({"pick": pick, "start": start, "end": end})
        last = pick[-1]
        i += size
    return out


def timeline(song: Song | None, info: dict, audio: Path, names: dict[str, str],
             words: list[list] | None = None) -> list[dict]:
    """The moments of a cut version (its json `info`: the placed lines, its length), in order, covering it all.
    `song` is the one the version sang (its sections and pictures), None when unknown: the lines only. `words`:
    what Whisper hears in the version ([word, start, end]): the lines the composer sings again outside the
    placed ones (a repeated chorus, a verse sung twice) are found in the stretches between them."""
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

    def gap(a: float, b: float, prev: int | None, nxt: int | None) -> None:
        """[a, b] between two placed lines: what the composer sings again there (Le Boulet, 17 Dec 2026: a whole
        block sung twice, then "administrative" alone, all taken for 27 s of solo), else moments without words."""
        t = a
        for found in lines_in([w for w in words or [] if w[1] >= a - 0.2 and w[2] <= b + 0.2], flat, prev):
            s, e, pick = max(found["start"], t), min(found["end"], b), found["pick"]
            if e - s < 0.4:
                continue
            if s - t >= GAP_S:
                bare(t, s, prev, nxt)
            elif moments and t > 0:
                moments[-1]["end"] = round(s, 2)
            else:
                s = t
            sung = [{"singer": _singer_slug(flat[k][2].singer, names), "text": flat[k][2].text} for k in pick]
            section = flat[pick[0]][1]
            moments.append({"start": round(s, 2), "end": round(e, 2), "kind": section.kind, "sung": True,
                            "singer": sung[0]["singer"], "text": " ".join(x["text"] for x in sung), "lines": sung,
                            "picture": section.picture, "part": "", "again": True})
            t = e
        if t == a or b - t >= GAP_S:
            bare(t, b, prev, nxt)
        elif moments:
            moments[-1]["end"] = round(b, 2)

    t, prev = 0.0, None
    for x in lines:
        start = x["start"]
        if start - t >= GAP_S:
            gap(t, start, prev, x["i"])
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
        gap(t, total, prev, None)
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


def wordless(moments: list[dict]) -> list[tuple[float, float]]:
    """The stretches without placed words, merged: where to listen again for lines the composer sang twice."""
    out: list[tuple[float, float]] = []
    for m in moments:
        if m["sung"]:
            continue
        if out and abs(out[-1][1] - m["start"]) < 0.05:
            out[-1] = (out[-1][0], m["end"])
        else:
            out.append((m["start"], m["end"]))
    return out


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


# A line of the pseudo-script that starts with a time of the song: « 0:19 », « 0:31 - 0:43 », « 1:06 : … »
TIMECODE = re.compile(r"^\s*(\d{1,2}):(\d{2})(?:\s*(?:-|–|à)\s*(\d{1,2}):(\d{2}))?\s*[:\-–]?\s*(.*)$")
# « 0 - 0:13 »: a start in whole minutes only with an end after it
SPAN_FROM_MINUTE = re.compile(r"^\s*(\d{1,2})()\s*(?:-|–|à)\s*(\d{1,2}):(\d{2})\s*[:\-–]?\s*(.*)$")


def author_directions(script: str) -> list[dict]:
    """The author's shot list in the pseudo-script (Le Boulet, tirage 1, 17 Dec 2026): a line that starts with a
    time of the song opens a direction, the lines below are its text, until the next time (or the end it gives).
    [] when the pseudo-script has no times: the lyricist's pictures are kept."""
    out = []
    for raw in script.splitlines():
        if m := TIMECODE.match(raw) or SPAN_FROM_MINUTE.match(raw):
            end = int(m[3]) * 60 + int(m[4]) if m[3] else None
            out.append({"start": int(m[1]) * 60 + int(m[2] or 0), "end": end,
                        "text": [m[5].strip()] if m[5].strip() else []})
        elif out and raw.strip():
            out[-1]["text"].append(raw.strip())
    for i, d in enumerate(out):
        # without an end: until the next time; the last one, until the singing changes (see direct)
        after = out[i + 1]["start"] if i + 1 < len(out) else None
        d["open"] = d["end"] is None and after is None
        d["end"] = min(x for x in (d["end"] if d["end"] and d["end"] > d["start"] else None, after, 10_000.0) if x is not None)
        d["text"] = " ; ".join(d["text"])
    return [d for d in out if d["text"]]


def direct(moments: list[dict], directions: list[dict]) -> list[dict]:
    """Each moment takes the author's direction it shares the most time with (the lyricist's picture stays in
    `picture`, the director follows `direction`). The last direction, given without an end (« 1:16 Mélenchon à
    la batterie », then nothing for the minute left), lasts while the singing stays as it was where it starts: a
    solo until the voice comes back, sung lines until they stop."""
    directions = [dict(d) for d in directions]
    for d in directions:
        if d.get("open"):
            at = next((i for i, m in enumerate(moments) if m["end"] > d["start"]), None)
            if at is not None:
                j = at
                while j + 1 < len(moments) and moments[j + 1]["sung"] == moments[at]["sung"]:
                    j += 1
                d["end"] = moments[j]["end"]
    for m in moments:
        share = {i: min(m["end"], d["end"]) - max(m["start"], d["start"]) for i, d in enumerate(directions)}
        best = max(share, key=share.get, default=None)
        m["direction"] = directions[best]["text"] if best is not None and share[best] > 0 else ""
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
                    + (f" · indication de l'auteur : {m['direction']}" if m.get("direction")
                       else f" · image prévue : {m['picture']}" if m["picture"] else ""))
    return "\n".join(rows)


def version_song(info: dict, current: Song | None) -> Song | None:
    """The song a version sang: kept in its json since 17 Dec 2026; for an older one, the current lyrics if they
    are still the ones it sang (else its sections and pictures are unknown)."""
    if info.get("song"):
        return Song.model_validate(info["song"])
    if current and info.get("lyrics") == ace_lyrics(fit_bars(current.model_copy(deep=True)), {}):
        return current
    return None
