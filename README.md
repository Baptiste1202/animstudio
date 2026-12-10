# AnimStudio

Application web locale qui transforme un pseudo-scénario en épisode vertical (9:16) de 60 à 90 s, prêt
pour TikTok. Tout tourne sur une seule tour Ubuntu (RTX 3090, 24 Go), avec des modèles ouverts et sans
service payant. Un humain valide chaque étape.

Contact : danslepetrin@proton.me

## Documentation

| Fichier | Contenu |
|---|---|
| [docs/JOURNAL.md](docs/JOURNAL.md) | Journal de bord : la chaîne actuelle, les étapes, les découvertes et leurs solutions (pour présenter le projet) |
| [docs/DONNEES_FINE_TUNE.md](docs/DONNEES_FINE_TUNE.md) | Chantier fine-tuning : décisions, état, ce qu'il reste à faire |
| [docs/GEMINI_A_GENERER.md](docs/GEMINI_A_GENERER.md) | Carnet des images et vidéos à générer dans Gemini (prompts prêts à coller) |
| [docs/REFERENCES_MISE_EN_SCENE.md](docs/REFERENCES_MISE_EN_SCENE.md) | Analyse de vidéos virales de référence : rythme, plans, gags, ce qu'on veut reprendre |
| [workers/voice_tools/README.md](workers/voice_tools/README.md) | Worker Docker de conversion de voix (Demucs + Chatterbox VC) |
| [docs/archives/](docs/archives/) | Notes anciennes (prototype sur services en ligne, novembre 2026) |

## La chaîne

```
pseudo-scénario
 → agent scénario (Gemma 4 31B via Ollama) : analyse, bible, 3 accroches, découpage en scènes
 → metteur en scène (même modèle) : cadrage, jeu, caméra, scène par scène
 → images de scène : FLUX 3 klein (ComfyUI) + LoRA du personnage
 → voix : Qwen3-TTS (voix clonée de chaque personnage)
 → vidéo : LTX-2.5 autour de la voix imposée
 → lèvres : LatentSync 1.6 · ambiance et bruitages : MMAudio
 → mixage, sous-titres et montage (ffmpeg)
```

Le détail, les mesures et les raisons de chaque choix sont dans le [journal](docs/JOURNAL.md).

## Lancement (sur la tour)

Ollama démarre tout seul (service système). Après un redémarrage, il faut deux terminaux :

```bash
# 1. ComfyUI (images, vidéo)
cd ~/ComfyUI && .venv/bin/python main.py --listen 127.0.0.1 --port 8188

# 2. AnimStudio : http://127.0.0.1:8770 (interface déjà construite dans frontend/dist)
cd ~/workspace/animstudio && source .venv/bin/activate && animstudio serve
```

Depuis un autre ordinateur : VS Code Remote-SSH sur la tour, qui relaie le port 8770.

`animstudio serve` recharge le code à chaque modification. Ne modifie donc pas le backend pendant une
génération : elle serait interrompue.

Pour développer l'interface avec rechargement à chaud, lancer `cd frontend && npm run dev` : l'interface
est alors sur http://localhost:5173 et relaie /api vers 8770. `animstudio serve --no-reload` coupe le
rechargement du backend.

## Installation

Prérequis : Python 3.12 ou plus, Node.js 20 ou plus, FFmpeg.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cd frontend && npm install && npm run build && cd ..
animstudio check
```

Les modèles de ComfyUI sont dans `~/ComfyUI/models`. Ils ont été téléchargés par les scripts
`~/ComfyUI/setup_*.sh`, dont certains visent des modèles écartés depuis. Les clés éventuelles restent dans le fichier env désigné par `env_file` (`config.yaml`), jamais dans le dépôt.

## Mode simulation (mock)

Il se règle par la case de la page Paramètres (`storage/settings.json`, qui prime sur `config.yaml`). En
simulation, le LLM et les générateurs sont remplacés par des simulations locales : images de test, clips
faits par FFmpeg, voix en bip. Cela sert à développer l'interface et à faire tourner les tests.

## Tests

```bash
pytest                                 # backend, dans un dossier temporaire, en simulation, sans réseau
cd frontend && npx tsc --noEmit -p .   # vérification des types de l'interface
```

## Organisation

| Dossier ou fichier | Rôle |
|---|---|
| `config.yaml` | modèles, fournisseurs, réglages (l'interface enregistre les siens dans `storage/settings.json`) |
| `styles.yaml` | styles visuels (réaliste 1789, peinture Arcane...) : suffixes de prompts |
| `modes/dessin_anime.yaml` | prompt système, rythmes, règles d'accroche, de mise en scène et de dialogue |
| `backend/animstudio/pipeline/` | les étapes : scénario, metteur en scène, images, animation, lèvres, visages, actualité |
| `backend/animstudio/providers/` | fournisseurs (ComfyUI local, simulations) |
| `backend/animstudio/llm/` | clients LLM (Ollama, Claude, simulation) : sortie JSON validée, une relance |
| `backend/animstudio/api/` | API REST de l'interface |
| `frontend/` | interface React (en français) |
| `workers/` | outils lancés à part (Docker) : lèvres, MMAudio, voix |
| `scripts/` | finition d'épisode, bancs d'essai, planche de clips (`contact_sheet.py`) |
| `storage/` | données de l'application (base, personnages, projets), **jamais dans git** |
| `output/` | médias produits hors de l'application, rangés par thème (voir `output/LISEZMOI.md`), **jamais dans git** |
