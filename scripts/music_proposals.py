"""Song proposals for a news scenario, before the music mode has its page in the app (16 Dec 2026).

    python scripts/music_proposals.py "Le Boulet de la République" ultra-vomit-la-puissance-du-pouvoir [n]

The lyricist (local LLM) turns the scenario into a song (every line word for word), then ACE-Step 1.5 composes n
versions (default 3), each waiting its turn on the GPU queue. Out: output/musique/<title>/ (chanson.json,
paroles.txt, proposition_<n>.flac).
"""

from __future__ import annotations

import asyncio
import glob
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

from animstudio.context import build_context
from animstudio.core import gpu_queue
from animstudio.core.config import load_config
from animstudio.pipeline import music
from animstudio.providers.local_comfy import free_comfyui, unload_ollama


def news_scenario(title: str) -> dict:
    for f in sorted(glob.glob("storage/news/*.json"), reverse=True):
        for sc in json.loads(Path(f).read_text()).get("scenarios", {}).values():
            if sc.get("title", "").strip().lower() == title.strip().lower():
                return sc
    raise SystemExit(f"scénario introuvable dans storage/news : {title}")


def main() -> None:
    title, ref_slug = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    c = build_context(load_config())
    sc = news_scenario(title)
    names = {m["slug"]: c.library.get(m["slug"]).name for m in sc["cast"]}
    # the script names speakers by first name in capitals (MARINE, LÉNA): each name word points to its slug
    keys = {w: slug for slug, name in names.items() for w in [name, *name.split()]}
    lines = music.scenario_lines(sc["script"], keys)
    ref = music.reference(c.storage.root, ref_slug)
    plain = unicodedata.normalize("NFKD", title.lower()).encode("ascii", "ignore").decode()
    out = Path("output/musique") / re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    out.mkdir(parents=True, exist_ok=True)
    song_file = out / "chanson.json"
    if song_file.is_file():
        song = music.Song.model_validate_json(song_file.read_text())
    else:
        looks = {s: c.library.get(s).description.split(".")[0][:160] for s in names}
        song = music.write_song(c.llm, title, lines, names, ref, looks=looks)
        song_file.write_text(song.model_dump_json(indent=1), encoding="utf-8")
    lyrics = music.ace_lyrics(song, names)
    (out / "paroles.txt").write_text(lyrics + "\n", encoding="utf-8")
    length = music.seconds(song)
    print(f"{song.title} : {len(song.sections)} sections, {length:.0f} s à {song.bpm} BPM\n{song.tags}\n\n{lyrics}\n", flush=True)
    for i in range(1, n + 1):
        with gpu_queue.gpu_job(f"Musique : {title} · proposition {i}"):
            free_comfyui(c.cfg.comfyui.url, need_gb=12, wait_s=60)
            asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
            t = time.time()
            graph = music.ace_graph(song.tags, lyrics, song.bpm, length, seed=i, prefix=f"animstudio/musique/{out.name}_{i}")
            dst = music.compose(c.cfg.comfyui.url, graph, out / f"proposition_{i}")
        print(f"proposition {i} : {dst} ({time.time() - t:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
