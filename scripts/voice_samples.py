"""One-off (11 Dec 2026): the voice references that were scattered in episode folders and output/voix/references
go onto the character sheets (voice.samples), with their exact words and the emotions they serve, and Léna's
video LoRA onto hers (video_lora). Each sheet gets a new version (the previous one stays in its history).
Since then the production command reads the sheets only: no per-episode copy of the references.

  .venv/bin/python scripts/voice_samples.py"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from animstudio.context import build_context
from animstudio.core.config import load_config
from animstudio.pipeline.clip_check import transcribe

OUT = Path("output")
EP4, EP5, REFS = OUT / "episodes/episode-4-v2/voix/in", OUT / "episodes/episode-5-planning-de-la-cour/voix/in", OUT / "voix/references"
T4 = json.loads((EP4 / "transcripts.json").read_text())
T5 = json.loads((EP5 / "transcripts.json").read_text())
MARINE = ("Interviews et discours publics de Marine Le Pen (YouTube, extraits du 11 déc. 2026, voix isolée par Demucs), "
          "voir output/voix/references/marine-lepen/")

# slug -> [(wav, words or None to transcribe, emotions, source)]
SAMPLES = {
    "lena": [(EP5 / "lena_intro.wav", T5["lena_intro.wav"], [], "Intro de l'épisode 2 (voix isolée), retenue le 9 déc. 2026")],
    "marine-lepen": [
        (EP5 / "lepen_posee.wav", T5["lepen_posee.wav"], [], MARINE + " · ton posé"),
        (EP5 / "lepen_colere.wav", T5["lepen_colere.wav"], ["angry", "excited"], MARINE + " · colère"),
        (EP5 / "lepen_amusee.wav", T5["lepen_amusee.wav"], ["happy", "surprised", "smug"], MARINE + " · amusée"),
    ],
    "jean-luc-melenchon": [(EP4 / "mel_ref.wav", T4["mel_ref.wav"], [],
                            "Réplique de synthèse de l'épisode 4 (pas un enregistrement réel) : à remplacer")],
    "emmanuelle-macron-4": [(REFS / "macron_ref.wav", T4["macron_ref.wav"], [],
                             "Adresse aux Français, 31 mars 2021, Présidence de la République, Licence Ouverte "
                             "(Wikimedia Commons), voix isolée par Demucs")],
    "donald-trump": [(REFS / "trump_ref.wav", None, [], "Vidéo officielle, domaine public (Wikimedia Commons), "
                                                         "voix isolée par Demucs")],
    "jordan-bardella": [(REFS / "bardella_ref.wav", None, [], "Épisode 3 (source d'origine non notée)")],
}
VIDEO_LORAS = {"lena": "lena_video_ltx25_v1.safetensors:1.0"}


def main() -> None:
    cfg = load_config()
    cfg.mock = False
    c = build_context(cfg)
    unknown = [wav for items in SAMPLES.values() for wav, words, _, _ in items if words is None]
    heard = dict(zip(unknown, transcribe(unknown)))
    for slug, items in SAMPLES.items():
        char = c.library.get(slug)
        samples = []
        for wav, words, emotions, source in items:
            key = f"library/characters/{slug}/voice/{wav.name}"
            if not c.storage.exists(key):
                c.storage.path(key).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(wav, c.storage.path(key))
            samples.append({"audio": key, "text": words or heard[wav], "emotions": emotions, "source": source})
        changes = {"voice": {**char.voice.model_dump(), "samples": samples}}
        if slug in VIDEO_LORAS:
            changes["video_lora"] = VIDEO_LORAS[slug]
        new = c.library.update(slug, changes)
        print(slug, f"v{new.version}", [(s.audio.rsplit("/", 1)[-1], s.emotions) for s in new.voice.samples], flush=True)


if __name__ == "__main__":
    main()
