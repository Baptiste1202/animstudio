# Architecture d'AnimStudio

*Mise à jour le 11 décembre 2026, après le rangement.*

AnimStudio fabrique les épisodes de « Dans le pétrin » sur la tour (RTX 3090), sans service payant. Tout se pilote
depuis l'application (http://127.0.0.1:8770, ou le tunnel depuis le portable).

## Le chemin d'un épisode

```mermaid
flowchart TD
    A["Page Actualité<br/>titres d'hier → 3 idées"] --> B["Scénario d'une idée<br/>(Gemma 4 31B)"]
    B --> C["Projet"]
    C --> D["Analyse → Bible → Accroche → Découpage<br/>(scènes, répliques, prompts)"]
    D --> E["Fabrication<br/>images → voix → clips → vérification → film"]
    E --> F["Export : episode.mp4<br/>et version sous-titrée"]
    S[("serie.yaml<br/>page Série")] -.-> A & B & D
    P[("Fiches personnages<br/>page Personnages")] -.-> B & D & E
    M[("modes/dessin_anime.yaml<br/>règles de cinéma")] -.-> D
```

| Étape | Où dans l'app | Ce qui travaille |
|---|---|---|
| Idées et scénario | Actualité | `pipeline/news.py`, LLM local (Ollama) |
| Idées de l'auteur (une phrase notée à la volée, étoffée en un clic, validée en projet) | Idées | `api/ideas.py`, même agent de scénario |
| Analyse, bible, accroche, découpage | Projet, étapes 1 à 4 | `pipeline/story.py` |
| Retouches d'une scène | Projet, étape « Scènes » | `api/scene_images.py`, `pipeline/director.py` |
| Fabrication | Projet, « Fabrication et export » | `production/run.py` (une seule commande) |

## Deux modes : Histoire et Musique

Chaque projet est en mode **Histoire** (`modes/dessin_anime.yaml` : un dessin animé parlé) ou **Musique**
(`modes/musique.yaml`). Le mode se choisit à la création du projet et peut changer ensuite (en-tête du projet).
Le mode Musique reprend tout le mode Histoire (`base: dessin_anime`) et n'écrit que ce qui change : le rythme
« épique », et des règles ajoutées (`rules+:`) pour les lignes chantées et le spectaculaire.

```mermaid
flowchart LR
    S["Scénario, analyse, bible"] --> C["Chanson<br/>parolier (Gemma) → HeartMuLa<br/>→ Whisper place les lignes"]
    C --> E["Écoute de la version choisie<br/>pipeline/listen.py"]
    E --> D["Découpage sur la chanson<br/>un plan par moment"]
    D --> F["Scènes, fabrication"]
```

- **Le parolier** chante les répliques mot pour mot, en une minute au plus : si elles n'y tiennent pas toutes, il
  garde des répliques entières, sans jamais en raccourcir une. Il laisse peu de moments sans paroles (deux sections
  instrumentales au plus).
- **La boucle.** La dernière ligne relance la première et la chanson finit sur la voix. Une version n'est jamais
  coupée en cours de route : elle dure un nombre entier de mesures, sans fondu de fin, et le dernier plan finit sur
  l'image de départ du premier.
- **Le compositeur** est HeartMuLa 3B RL (Apache 2.0, `~/music-models/heartlib`, réglage `music:` de la
  configuration). Il reçoit des étiquettes courtes, un seul genre en tête. ACE-Step turbo reste disponible pour
  comparer.
- **L'écoute** (`pipeline/listen.py`) découpe la version choisie en moments : chaque ligne chantée (qui, quand,
  l'image prévue par le parolier) et chaque moment sans paroles (intro, solo, break, pause : plus de 5 s se coupe en
  parties). Chaque moment a son énergie, mesurée sur le son : calme, moyenne, forte, pic, montée, explosion.
  Le panneau Musique la montre (« Ce qu'entend le metteur en scène »).
- **Le metteur en scène** écrit exactement un plan par moment. La durée et les paroles de chaque plan viennent de la
  chanson. Un moment sans paroles reçoit une action qui fait avancer l'histoire, et plus la musique est forte, plus le
  plan est spectaculaire. Pas d'ambiance ni de bruitage : la chanson est la bande-son.
- **À faire : la fabrication d'un clip.** Couper la voix chantée de la version pour chaque plan (lèvres), puis
  monter le film sur la chanson entière.

**Plus tard, plusieurs séries.** Aujourd'hui, `serie.yaml` décrit une seule série (1789). Chaque série aura son
univers, ses personnages, son style (réaliste, Arcane, animé japonais) et son mode par défaut (Histoire ou Musique) :
par exemple une seconde série tirée de GTA.

## Où sont les règles (un seul endroit chacune)

| Quoi | Fichier | Modifiable dans l'app |
|---|---|---|
| La série : univers, satire, langue, ouverture, fin | `serie.yaml` | page **Série** |
| Les règles de cinéma (cadrage, caméra, durée des plans) | `modes/dessin_anime.yaml` | non (rarement touché) |
| Chaque personnage : visage, tenue, éléments cultes, voix de référence, LoRA vidéo | fiche du personnage (`storage/library/characters/<nom>/`) | page **Personnages** |
| Réglages techniques (modèles, flux RSS, chemins) | `config.yaml` | page **Paramètres** (en partie) |

Tous les agents lisent `serie.yaml` : l'agent d'actualité (idées, scénario) et ceux de l'histoire (analyse, accroche,
découpage). Changer une règle de la série, c'est la changer partout.

## La fabrication

Un bouton dans l'app (« Fabrication et export ») lance `python -m animstudio.production.run <projet>`, en arrière-plan.
L'app peut redémarrer : la fabrication continue. Les étapes, dans l'ordre :

1. **images** : d'abord, les scènes dont l'auteur a changé « ce qui se passe » ou une réplique voient leurs prompts
   réécrits par le metteur en scène (le moins de changements possible). Puis les images de départ (et de fin) des
   scènes qui n'en ont pas, y compris celles dont le prompt vient de changer. FLUX 3 klein, HD, visages retouchés.
2. **voix** : répliques tirées des scènes, 3 prises par réplique avec Qwen3-TTS. La voix est clonée de l'extrait de
   référence du personnage, choisi selon l'émotion. Whisper garde la prise qui dit le mieux le texte.
3. **clips** : LTX-2.5 en 720p (modèle complet) autour de la voix imposée. Le LoRA vidéo du personnage s'applique sur
   ses plans seul. Les lèvres sont redessinées par LatentSync (40 étapes) seulement si elles suivent mieux la voix
   que celles de LTX. MMAudio fait l'ambiance et les bruitages.
4. **vérification** : chaque clip est contrôlé : lèvres, voix entendue, visage, et un coup d'œil de Gemma sur trois
   images. Un plan raté est refait une fois ; la meilleure version est gardée. Les petits défauts d'accessoires ne
   comptent pas : le public les commente.
5. **film** : chaque plan est coupé sur ses mots, puis on monte la version avec sous-titres et la version sans.

### Quand l'auteur change une scène

| Ce qui change | Ce qui suit, tout seul |
|---|---|
| Une réplique (texte ou émotion) | Le prompt vidéo, qui reprend les répliques. La voix est refaite. Les prompts d'image et d'animation sont relus par le metteur en scène. |
| « Ce qui se passe » | Les prompts d'image et d'animation, réécrits par le metteur en scène. L'image est redessinée si son prompt a changé. |
| Les personnages à l'image | Les prompts sont réécrits tout de suite. |
| L'image de départ | Le mouvement est réadapté à l'image avant d'animer. |
| Un prompt écrit à la main | Il est gardé tel quel : il vaut pour la scène telle qu'elle est. |

Dans l'atelier des scènes, une scène à mettre à jour porte la marque « prompts ». Deux boutons : un pour les scènes
modifiées, un autre (« Tout revérifier ») pour relire les prompts de toutes les scènes d'un coup.

Dossier de travail : `output/episodes/<épisode>/` (prises de voix, clips intermédiaires, `production.log`,
`verification.md`). Chaque clip devient une nouvelle version de sa scène dans l'app : on peut toujours revenir à une
version précédente.

## Les programmes sur la tour

| Programme | Rôle | Où |
|---|---|---|
| L'app (FastAPI + React) | tout piloter | `backend/`, `frontend/` |
| Ollama, Gemma 4 31B | écrire, relire, regarder les images | service local |
| ComfyUI | images (FLUX 3 klein), vidéo (LTX-2.5) | `~/ComfyUI` |
| Qwen3-TTS | voix clonées, voix inventées | `workers/voices/`, venv `~/.local/share/tts-tests/qwen` |
| Whisper | vérifier ce que disent les voix | `scripts/transcribe.py`, venv `~/.local/share/whisper-venv` |
| LatentSync, MMAudio | lèvres, bruitages | conteneurs Docker (`workers/lipsync`, `workers/mmaudio`) |

L'app et ComfyUI tournent comme services utilisateur (`systemd-run --user --unit=animstudio-app`,
`--unit=comfyui`) : ils survivent à la fermeture d'un terminal ou d'une session. Une fabrication lancée depuis l'app
vit dans le service de l'app (l'arrêter l'arrête aussi).

### La file d'attente de la carte

Une seule carte de 24 Go sert à tout. Chaque génération prend un ticket dans `storage/gpu/queue.json`
(`core/gpu_queue.py`, verrou de fichier, donc commun à l'app, à la fabrication et aux scripts d'entraînement) et
attend son tour, dans l'ordre d'arrivée. Un ticket déjà tenu laisse passer les appels imbriqués (le clip d'une
scène tient la carte pendant son image, sa vidéo et ses lèvres). Les tickets d'un processus mort sont marqués en
échec. Le panneau de droite de l'app (`GpuQueue.tsx`, `/api/gpu-queue/jobs`) montre la file. La croix retire une
génération en attente, jamais celle qui tourne.

Les essais de voix pendant une fabrication passent par le processeur (plus lents) au lieu d'attendre la carte.

## Ce qui reste hors de l'app

- Entraîner un LoRA (image ou vidéo) : ai-toolkit, lancé à la main, qui fait la queue dans la file de la carte. Le
  fichier d'un personnage se renseigne ensuite dans sa fiche (styles réalistes seulement). Celui d'un style va dans
  `styles.yaml` (`video_lora`) : il appartient au style, l'app ne le montre pas et s'applique à tous les plans de
  ce style.
- Télécharger un extrait de voix réelle (yt-dlp, isolation par Demucs). L'extrait s'ajoute ensuite dans la fiche.
- La publication sur TikTok, et la musique, ajoutée depuis TikTok.
