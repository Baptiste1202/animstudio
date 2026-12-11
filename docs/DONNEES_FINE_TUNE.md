# Fine-tuning : décisions et état du chantier

Note de reprise. Elle dit où en est le chantier, pour qu'une autre session (ou une autre personne) puisse le
reprendre sans l'historique de la conversation. Les prompts à envoyer à Gemini sont dans
[GEMINI_A_GENERER.md](GEMINI_A_GENERER.md).

## Décisions

- **LTX-2.5 reste le modèle vidéo** (comparatif du 9 déc.). Aucun autre modèle n'est à la fois ouvert et
  utilisable sur la tour :

  | Modèle | Poids ouverts ? | Pourquoi on ne le prend pas |
  |---|---|---|
  | FLUX 3.1 Video (BFL) | non (API, licence entreprise) ; FLUX 3 Dev promis, pas sorti | API payante |
  | Black Falcon | non (revendeur payant, modèle non nommé) | API payante |
  | Seedance 2.5 / 2.0, Kling 4.0, Wan 3.0 | non | API payante |
  | MAGI-2 Preview | oui (Apache 2.0) | 114 Md de paramètres, environ 307 Go |
  | MiniMax H3 | oui (licence maison) | la licence exclut l'UE |

- **Une LoRA vidéo d'identité plutôt qu'une LoRA de style** (10 déc.) :
  - En réaliste, LTX ne dérive pas de style : une LoRA de style ne servirait à rien.
  - Ce qui dérive, c'est le **visage de Léna** quand elle bouge (d'où `face_fix`).
  - Le style Arcane, lui, dérive : une LoRA de style + identité aura du sens plus tard, avec le même procédé.
- **Les clips d'entraînement viennent de Gemini (Veo)**, en image puis vidéo, à partir des photos sources de
  Léna. Les images de l'application sont moins bonnes comme point de départ, et ses références faites par
  l'application ont été retirées de sa fiche.
- **Les agents (LLM) seront fine-tunés plus tard**, à partir des corrections de l'auteur, d'abord pour les
  dialogues.

## 1. LoRA vidéo de Léna

### Clips de Léna (Gemini)

- Ils sont dans `output/lora/video/lena_gemini/`, nommés `img_<clip>.jpeg` et `vid_<clip>.mp4`. Le suivi
  des clips est dans [GEMINI_A_GENERER.md](GEMINI_A_GENERER.md).
- **10 déc.** : 1a (selfie) et 1b (comptoir) sont faits. Ce sont deux vidéos de 10 s en 720x1280 à 24 i/s,
  avec le son. Les deux sont validées : un seul plan, le visage stable, pas de filigrane.
- Pour vérifier un nouveau clip :
  - les coupes : `ffmpeg -i <clip> -vf "select='gt(scene,0.3)',showinfo" -f null -` ;
  - le visage : une bande d'images à 1 i/s ;
  - le filigrane : regarder les bords haut et bas.

### Clips de l'influenceuse (projet IA_farm)

- 30 clips sont arrivés par la clé USB. La planche est dans `output/lora/video/candidats/`, faite par
  `scripts/contact_sheet.py <dossier>`.
- L'auteur en a gardé 15 : 1, 2, 9 à 18, 20, 25 et 30. Ils sont dans
  `output/lora/video/retenus/gemini_influenceuse/`.
- Les clips 01, 14 et 15 avaient deux plans : ils sont coupés en a/b. Les originaux sont dans
  `_originaux_multi_plans/`.
- **Correction (10 déc.)** : ces clips montrent bien Léna (même personnage, générés à partir de ses photos).
  Ils peuvent donc aller dans la LoRA, mais seulement ceux où elle reste fidèle.
- **Mesure** : `scripts/face_similarity.py` compare le visage de chaque clip aux photos sources `src_02` à
  `src_04`. Les témoins : ses clips Gemini de la boulangerie font 0,76 à 0,79, son portrait réaliste 0,81,
  une autre femme 0,23. La planche des visages est `output/lora/video/retenus/visages_vs_lena.jpg`.

  | Verdict | Clips (score médian) |
  |---|---|
  | Fidèles | 30 (0,76), 01b (0,73), 11 (0,72), 15b (0,70), 13 (0,68), 17 (0,66), 16 (0,61) |
  | Acceptables | 01a (0,60, casque), 14a (0,52, armure, éclairs de lumière) |
  | Trop éloignés | 14b (0,42 : carré noir à frange et rouge à lèvres foncé) ; 02 (0,53), 12 (0,49), 18 (0,48) : la série des selfies au miroir, yeux bruns et peau plus foncée ; 15a (0,46 : visage minuscule) |
  | Douteux | 09 (0,45 : visage petit, souvent caché), 10 (0,47) et 20 (0,48) : yeux foncés ; 25 (0,45 : de profil, visage trouvé sur 4 images sur 10) |

- **Décision (10 déc.)** : l'auteur écarte 02, 09, 10, 14b, 15a, 20 et 25, rangés dans `_ecartes/`. Il
  reste 11 clips. 12 et 18 (yeux bruns) sont gardés pour l'instant, alors que la mesure les juge trop éloignés.

### Entraînement (essai v1, 10 déc.)

- **Jeu de données** (`~/ai-toolkit/datasets/lena_video_v1` et `lena_video_v1_short`) : 27 segments sans le
  son, en 720x1280 à 24 i/s.
  - 25 segments de 81 images (3,4 s) : 3 par clip Gemini de 10 s (1a, 1b, 1c, 2a et 30), 2 pour 11, 13, 16 et
    17, 1 pour 01a et 14a.
  - 2 segments de 41 images pour les clips courts 01b et 15b.
  - 12 et 18 sont écartés : leurs yeux bruns apprendraient une dérive du visage.
- **Légendes** : écrites par Gemma 4 31B à partir de 3 images par segment (début, milieu, fin). Elles
  commencent par « Léna, a woman, » et décrivent le cadrage, l'action, la tenue, la coiffure et le lieu, sans
  les traits du visage, que la LoRA doit apprendre.
- **Config** : `~/ai-toolkit/config/lena/lena_video_ltx25_v1.yaml`, avec arch `ltx2.5` et les fichiers int8
  ConvRot de ComfyUI utilisés sur place (`MODELS_PATH=~/ComfyUI/models`). Rang 32, lr 1e-4, 2000 pas,
  384x672 et 81 images (bucket de la résolution 512), légendes et latents en cache sur disque.
- **Ça tient sur la tour** (test de charge du 10 déc.) : environ 6,7 s par pas, donc à peu près 4 h pour 2000
  pas. Il a fallu sept essais. Les réglages qui comptent :
  1. Tout le transformer reste en mémoire vive et passe sur la carte couche par couche
     (`layer_offloading_transformer_percent: 1.0`). À 35 %, les 65 % restants occupaient 14 Go de la carte :
     plus de place pour l'encodeur de texte.
  2. L'encodeur de texte (Gemma 4 12B, environ 14 Go) reste entier sur la carte
     (`layer_offloading_text_encoder_percent: 0`). Déchargé par couches, il se recopie sur la carte et
     déborde. Il est libéré après l'encodage des légendes.
  3. `low_vram: false`. Avec `true`, ai-toolkit ramène l'encodeur de texte en mémoire vive après les
     légendes : 14 Go de plus, et la machine n'a que 30 Go.
  4. `num_workers: 0` : les processus de lecture copient de la mémoire d'un processus de plus de 20 Go.
  5. Le jeu des 2 clips courts (41 images) est mis de côté : le passage du VAE manquait de mémoire vive à
     ce moment-là. Il pourra revenir une fois ses latents mis en cache à part.
- **Lancement** : `~/ai-toolkit/train_lena_video_v1.sh` (journal `~/ComfyUI/logs/train_lena_video_v1.log`).
  Il attend que la carte soit libre, entraîne, puis copie la LoRA dans `ComfyUI/models/loras/`. Une
  sauvegarde tous les 250 pas permet de comparer les étapes.
- **Testée la nuit du 10 au 11 déc. : elle marche.** Ressemblance avec les photos de Léna de 0,30 à 0,63 sur
  un plan où elle se retourne, et de 0,65 à 0,76 sur les plans de l'épisode « Le Planning de la Cour », où
  elle est seule à l'image (ses clips Gemini : 0,76 à 0,79). Détails dans le journal ; script
  `scripts/test_lora_video.py`, résultats dans `output/lora/lena_video/test_v1/`.
- **Utilisation** : `finish_episode.py ... clips --lora lena=lena_video_ltx25_v1.safetensors:1.0`, sur les
  plans où Léna est seule. Pas encore dans l'interface de l'application.
- **Défaut à corriger dans la v2** : des voitures modernes derrière les fenêtres (les clips de l'influenceuse
  sont filmés dans le Paris d'aujourd'hui). Pour la v2 : retirer ou recadrer les clips avec une rue moderne
  visible, ou les légender (« modern street outside ») pour que la LoRA ne l'apprenne pas comme faisant
  partie de Léna.
- Il faudra ensuite plus de clips (20 à 50 clips de 3 à 5 s) : les séries Gemini à venir, et nos meilleures
  prises LTX.
- Les conditions d'utilisation de Google sur l'entraînement à partir de vidéos générées restent à vérifier.

## 2. Journal des corrections de l'auteur (en cours)

**But** : garder tout ce que l'auteur fait avec ce qu'écrivent les agents, comme données de fine-tune (SFT et
paires de préférence).

- **Fait** : deux tables ont été ajoutées dans `backend/animstudio/core/db.py`. Elles sont créées au
  démarrage et ne sont encore utilisées par rien.
  - `LLMCallRow` (`llm_calls`) : chaque appel LLM répondu (objectif, modèle, system, user, nombre d'images,
    sortie JSON).
  - `FeedbackRow` (`feedback`) : `kind` = `edit` | `accepted` | `choice`, avec le champ, la valeur avant et
    après, et un contexte JSON.
- **Reste à faire** :
  1. `core/feedback.py` (`FeedbackLog`) :
     - `record_call` ;
     - `record_edit`, qui fusionne les retouches d'un même champ (projet, scène, champ) faites à moins de
       30 min d'intervalle, et supprime la ligne si l'auteur est revenu à la valeur de départ ;
     - `record_choice`.
  2. Un enveloppeur `RecordingLLM` autour du client LLM. Il délègue les attributs (`name`, `.calls`, dont les
     tests ont besoin), n'enregistre que le texte (pas les images en base64) et ne casse jamais une
     génération si l'écriture du journal échoue. Il se branche dans `context.py`, avec un champ
     `AppContext.feedback`.
  3. Les points de branchement :
     - `update_scene` (`api/projects.py`) : seulement les clés envoyées par l'auteur, pas les prompts
       réécrits par `_follow_characters`. Les champs de contenu sont : summary, characters, location, view,
       image_prompt, animation_prompt, camera, dialogues, sfx, ambience, duration_s, end_image_prompt,
       end_location, use_last_image, video_prompt_override.
     - Le bouton « Appliquer » du metteur en scène (`SceneDirector.tsx`) envoie
       `applied_from: "director"`, que le backend retire et enregistre comme `accepted`.
     - `update_project` : title, script, bible, caption, hashtags, hook.
     - `choose_hook` : un `choice`, avec les variantes en contexte.
     - `api/news.py` `make_project` : l'idée choisie parmi les idées proposées.
  4. `scripts/export_feedback.py` :
     - il écrit `output/feedback/<date>/*.jsonl` et des statistiques par agent et par champ ;
     - il relie chaque retouche à l'appel LLM qui avait écrit la valeur « avant » : l'appel le plus récent
       du même projet (ou sans projet) dont la sortie contient les textes de cette valeur ;
     - il exclut les appels `provider == "mock"`.
  5. `tests/test_feedback.py`.
- **Après** : quand on aura quelques centaines de paires, fine-tune QLoRA de Gemma 4 31B (Unsloth, 24 Go,
  c'est serré), d'abord pour les dialogues. Avant ça, il faut un jeu d'évaluation fixe : une vingtaine de
  sujets et une grille de notes.

## 3. Clips populaires TikTok/YouTube (l'auteur choisit)

- L'auteur fait la sélection. Il faudra un script qui prend une liste d'URL et fait :
  1. le téléchargement avec yt-dlp ;
  2. le découpage en plans avec PySceneDetect (pas encore installé dans `.venv`) ;
  3. la transcription avec Whisper ;
  4. une description de chaque plan par Gemma (vision).
- On en tire des paires synopsis → découpage et répliques, utiles pour le metteur en scène et les dialogues.
- Ces clips restent pour un usage interne seulement (droits d'auteur).
