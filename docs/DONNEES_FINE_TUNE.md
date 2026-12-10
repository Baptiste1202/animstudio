# Données pour le fine-tuning : plan et état (10 déc. 2026)

Note de reprise : ce fichier dit où en est le chantier, pour qu'une autre session (ou une autre personne)
puisse le reprendre sans l'historique de la conversation.

## Contexte : pourquoi fine-tuner, et quoi

Comparatif fait le 9 déc. (FLUX 3.1 Video de BFL, Black Falcon et le classement Higgsfield Arena) :

| Modèle | Poids ouverts ? | Utilisable sur la tour ? |
|---|---|---|
| FLUX 3.1 Video (BFL) | non (API, licence entreprise) ; FLUX 3 Dev promis, pas sorti | non |
| Black Falcon | non (revendeur payant, modèle non nommé) | non |
| Seedance 2.5 / 2.0, Kling 4.0, Wan 3.0 | non (API) | non |
| MAGI-2 Preview | oui (Apache 2.0) | non : 114 Md de paramètres, environ 307 Go |
| MiniMax H3 | oui (licence maison) | non : la licence exclut l'UE |

**Conclusion** : LTX-2.5 reste le seul modèle vidéo ouvert utilisable. On l'améliore avec des LoRA, et on
améliore les agents (dialogues surtout) avec nos propres données.

Priorités retenues :

1. Une **LoRA vidéo LTX** (style dessin animé et Léna en mouvement), entraînée sur des clips de bonne qualité.
2. Un **journal des corrections** de l'auteur, qui servira plus tard au fine-tune du LLM (dialogues, mise en scène).
3. Des **clips populaires TikTok/YouTube** choisis par l'auteur, analysés pour en tirer des exemples
   synopsis → découpage → répliques.

## 1. Clips pour la LoRA vidéo

### a) Vidéos Gemini du projet IA_farm (sur le portable)

- **Fait (10 déc.)** : 30 clips copiés depuis la clé USB vers `output/lora-video/candidats/gemini/` (hors git).
  La planche numérotée est `output/lora-video/candidats/planche_gemini.jpg`, avec la liste dans le `.txt` à
  côté. Elle a été faite par `scripts/contact_sheet.py <dossier>`.
- **Constats** :
  - Les 26 clips de l'influenceuse sont **photoréalistes**, en 1080x1920 et durent 8 s. Ils peuvent servir pour
    le mouvement et pour un mode réaliste, mais pas pour une LoRA de style dessin animé : ils
    pousseraient LTX vers le réalisme.
  - Les clips 01, 04, 08, 14, 15 et 19 contiennent **plusieurs plans** : il faut les couper en plans uniques
    ou les écarter.
  - Les clips 27 à 29 sont des paysages faits avec Wan 2.2, sans personnage.
- **À faire** : l'auteur dit quels numéros garder.
- Les vidéos de l'application Gemini portent un **filigrane visible** (Veo) : il faut le recadrer ou le
  masquer, sinon la LoRA l'apprend.

### b) Nouveaux clips Gemini (abonnement étudiant : 3 vidéos par jour)

**Principe** : animer **nos propres images de départ** (style de l'application, Léna) avec Veo, en image →
vidéo, au format 9:16. Les clips montrent ainsi notre style avec un mouvement de bonne qualité. On vise les
mouvements que LTX rate aujourd'hui.

| Lot | Ce qu'on demande | Clips |
|---|---|---|
| 1 | Plan rapproché taille, caméra fixe, un personnage dit une réplique en français ; Léna en selfie | 5 |
| 2 | Champ / contrechamp : l'un parle à quelqu'un hors champ, l'autre écoute et réagit (hochement, sourcil) | 5 |
| 3 | Celui qui écoute est vivant : bras croisés, regard, respiration, sans parler | 4 |
| 4 | Un personnage entre dans le champ en marchant à vitesse naturelle (Macron entre dans la boulangerie) | 4 |
| 5 | Lente avancée de 2 s **qui s'arrête**, puis caméra fixe (défaut actuel : l'avancée continue) | 4 |
| 6 | Deux ou trois personnages restent tous dans le cadre pendant un mouvement de caméra | 4 |
| 7 | Gestes des mains (tendre une baguette, compter des pièces) : les mains se déforment chez LTX | 4 |
| 8 | Tête qui tourne du profil vers le trois-quarts puis la face | 3 |

Cela fait **33 clips, soit environ 11 jours**. Chaque prompt est en anglais et finit par
« No background music. ».

Exemple de prompt pour le lot 5 :

> Slow push-in on the two characters for two seconds, then the camera stops and stays still. Léna, behind the
> counter, crosses her arms and raises an eyebrow while Macron talks. Both stay fully in frame. Natural
> gestures. No background music.

À vérifier avant d'entraîner : les conditions d'utilisation de Google sur l'usage des vidéos générées pour
entraîner un modèle.

### c) Entraînement

- On mélange les clips Gemini retenus et nos meilleures prises LTX.
- Il faut entre 20 et 50 clips de 3 à 5 s, avec des légendes écrites par Gemma.
- **Point à vérifier** : on ne sait pas encore si une LoRA LTX-2.5 (22 Md de paramètres) s'entraîne sur 24 Go
  de VRAM avec ai-toolkit et le déchargement en mémoire vive. Si ce n'est pas possible, louer un GPU est
  payant : il faut demander l'accord avant.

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
