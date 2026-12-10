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

- Ils sont dans `output/lora-video/lena_gemini/`, nommés `img_<clip>.jpeg` et `vid_<clip>.mp4`. Le suivi
  des clips est dans [GEMINI_A_GENERER.md](GEMINI_A_GENERER.md).
- **10 déc.** : 1a (selfie) et 1b (comptoir) sont faits. Ce sont deux vidéos de 10 s en 720x1280 à 24 i/s,
  avec le son. Les deux sont validées : un seul plan, le visage stable, pas de filigrane.
- Pour vérifier un nouveau clip :
  - les coupes : `ffmpeg -i <clip> -vf "select='gt(scene,0.3)',showinfo" -f null -` ;
  - le visage : une bande d'images à 1 i/s ;
  - le filigrane : regarder les bords haut et bas.

### Clips de l'influenceuse (projet IA_farm)

- 30 clips sont arrivés par la clé USB. La planche est dans `output/lora-video/candidats/`, faite par
  `scripts/contact_sheet.py <dossier>`.
- L'auteur en a gardé 15 : 1, 2, 9 à 18, 20, 25 et 30. Ils sont dans
  `output/lora-video/retenus/gemini_influenceuse/`.
- Les clips 01, 14 et 15 avaient deux plans : ils sont coupés en a/b. Les originaux sont dans
  `_originaux_multi_plans/`.
- Ces clips **ne vont pas dans la LoRA Léna** : le visage d'une autre femme mélangerait les deux identités.
  Ils restent en réserve.

### Entraînement (à faire)

- Il faut entre 20 et 50 clips de 3 à 5 s, avec des légendes écrites par Gemma. On ajoute nos meilleures
  prises LTX.
- **Point à vérifier** : on ne sait pas encore si une LoRA LTX-2.5 (22 Md de paramètres) s'entraîne sur
  24 Go de VRAM avec ai-toolkit et le déchargement en mémoire vive. Si ce n'est pas possible, louer un GPU
  est payant : il faut demander l'accord avant.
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
