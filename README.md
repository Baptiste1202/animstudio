# AnimStudio

Application web locale qui transforme un pseudo-scénario en dessin animé vertical (9:16)
d'au moins 60 s, prêt pour TikTok. V1 : un seul mode, « Dessin animé ».

danslepetrin@proton.me

**Journal de bord** (étapes, découvertes, solutions) : [docs/JOURNAL.md](docs/JOURNAL.md).

> État : bibliothèque de personnages (images finales générées par Seedream ou Nano Banana) et
> **agent scénario (étapes 1 à 4)**, bibliothèque de lieux, **images de scène (étape 5)** et
> **animations (étape 6 : Seedance avec voix native, Wan 2.2 sur ton endpoint)** opérationnels.
> L'étape 7 (son et montage) est la suite.

## Installation (Windows, PowerShell)

Prérequis : Python 3.12 ou plus (3.13 conseillé), Node.js 20 ou plus, FFmpeg dans le PATH.

```powershell
cd C:\Users\bateb\source\repos\IA_farm_bot_anime
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
cd frontend; npm install; npm run build; cd ..
animstudio check
```

`animstudio check` vérifie la configuration, le fichier de clés, FFmpeg et le mode simulation.

### Clés API

Les clés ne sont jamais copiées dans ce projet. Par défaut, AnimStudio lit le `.env` d'IA_farm
(`env_file: ../IA_farm/.env` dans `config.yaml`). Pour un fichier dédié : copier `.env.example`
en `.env`, le remplir, puis mettre `env_file: .env`.

## Lancement

Sur la tour (Linux), après un redémarrage, deux terminaux (Ollama démarre tout seul) :

```bash
# 1. ComfyUI (images, vidéo)
cd ~/ComfyUI && .venv/bin/python main.py --listen 127.0.0.1 --port 8188

# 2. AnimStudio : http://127.0.0.1:8770 (interface déjà construite dans frontend/dist)
cd ~/workspace/animstudio && source .venv/bin/activate && animstudio serve
```

Sous Windows (ancienne installation) : `.venv\Scripts\activate` puis `animstudio serve`.

Pour développer l'interface avec rechargement à chaud, dans deux terminaux :

```powershell
animstudio serve --reload   # API sur 8770
cd frontend; npm run dev    # interface sur http://localhost:5173 (relaie /api vers 8770)
```

## Mode simulation (mock)

Activé par défaut (`mock: true` dans `config.yaml`, ou case à cocher dans Paramètres).
Claude et tous les fournisseurs sont remplacés par des simulations locales : images de test,
clips fabriqués par FFmpeg, voix en bip, bruitages en souffle. Les contraintes (durées, résolutions)
et les **estimations de coût** sont celles des vrais modèles, mais rien n'est dépensé.
Quitter le mode simulation demande une `ANTHROPIC_API_KEY`.

## Tests

```powershell
pytest
```

Les tests tournent dans un dossier temporaire, en mode simulation, sans réseau.

## Organisation

| Dossier / fichier | Rôle |
|---|---|
| `config.yaml` | modèles, endpoints, prix unitaires, budget (les réglages de l'interface vont dans `storage/settings.json`) |
| `styles.yaml` | styles visuels (suffixes de prompts, prompt négatif) |
| `modes/dessin_anime.yaml` | prompt système de Sonnet, rythmes, règles d'accroche, de fin et de dialogue |
| `workflows/` | workflow ComfyUI Wan 2.2 (repris d'IA_farm) |
| `backend/animstudio/core/` | configuration, modèles de données, SQLite, stockage, bibliothèque, coûts, budget |
| `backend/animstudio/llm/` | client Claude (sortie JSON validée, relance unique) et simulation |
| `backend/animstudio/pipeline/scene_images.py` | étape 5 : choix des références (personnages, lieu, style) et prompt de l'image de départ |
| `backend/animstudio/pipeline/story.py` | agent scénario : prompts, contrôles (durées, casting, une voix par scène), réponses simulées |
| `backend/animstudio/providers/` | interfaces des fournisseurs, contraintes et prix, simulations |
| `backend/animstudio/api/` | API REST de l'interface |
| `frontend/` | interface React (en français) |
| `storage/`, `output/` | données et médias locaux, **jamais dans git** |

## Fournisseurs prévus

| Usage | Fournisseur | Où |
|---|---|---|
| Vidéo | Wan 2.2 (ton endpoint `k2cdl7lkmglt7r`), Wan 2.2 public, Seedance 1.5 Pro | RunPod |
| Images | Seedream 4.0 T2I / Edit | RunPod public |
| Voix | Minimax Speech 02 HD ; Chatterbox multilingue (à déployer) | RunPod |
| Lèvres | InfiniteTalk image → vidéo (public) ; doublage vidéo → vidéo (worker du Hub) | RunPod |
| Bruitages | MMAudio (worker à écrire) | RunPod |
| Conversion de voix | Chatterbox VC + Demucs (worker à écrire) | RunPod |

## Règle RunPod : rien ne tourne pour rien

Les endpoints auto-hébergés ont **0 worker minimum** et **2 s d'inactivité** avant l'arrêt :
un worker n'est facturé que pendant un job (plus 2 s). AnimStudio ne lance jamais de job de test,
envoie les clips d'un lot ensemble et enchaîne les clips dépendants sans attendre, pour éviter de
repayer un démarrage à froid.

## Feuille de route

- **P0** : squelette, mode simulation, interface de base. ✅
- **P1** : banc d'essai voix (Wan / Seedance, doublage, conversion de voix) et prototype de bout
  en bout (2 scènes en 480p, moins de 2 $).
- **P2** : bibliothèque de personnages ✅ ; agent scénario ✅ (analyse et questions, bible, 3 accroches,
  découpage où chaque personnage du casting a un rôle) ✅ ; lieux ✅ ; images de scène (5) ✅ ;
  animations (6) ✅ ; à venir : son et montage (7).
- **P3** : workers auto-hébergés (`workers/mmaudio`, `workers/voice_tools`), README de déploiement.
- **P4** : page Coûts complète (graphique, comparaison Wan / Seedance), export final.

### Pistes d'amélioration (prêtes, pas activées)

- **Voix verrouillée (variante D)** : `workers/voice_tools` (Demucs + Chatterbox VC) ramène la voix native
  de Seedance vers la voix de référence du personnage, en gardant le rythme et les bruitages. Testé en local
  le 15 nov. (clip de 5 s : 42 s sur processeur). Pas déployé : au banc d'essai, Seedance a gardé la même voix
  sur 3 répliques (même description de voix, même seed). À déployer si la voix dérive (voir son README,
  environ 0,003 $ par clip). Le fournisseur est déjà branché dans AnimStudio (`chatterbox_vc`).
