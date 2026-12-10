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
- **Choix de l'auteur (10 déc.)** : 1, 2, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 25 et 30. Ils sont copiés
  dans `output/lora-video/retenus/gemini_influenceuse/`, avec la planche `planche_retenus.jpg` à côté.
  - Les clips 01, 14 et 15 avaient deux plans : ils sont coupés en 01a/01b, 14a/14b et 15a/15b. Les coupes
    sont repérées image par image, parce que 01 et 14 passent d'un plan à l'autre par un fondu que la
    détection de scènes de ffmpeg ne voit pas.
  - Les originaux sont dans `_originaux_multi_plans/`.
  - Il n'y a pas de filigrane visible sur ces clips.
- **Usage** : ces clips ne vont **pas** dans une LoRA Léna. Le visage d'une autre femme mélangerait les deux
  identités. Ils restent en réserve pour une éventuelle LoRA « mouvement réaliste », dont le gain sera faible,
  parce que LTX est déjà réaliste.

### b) Nouveaux clips Gemini : LoRA d'identité de Léna réaliste (3 vidéos par jour)

**Décision (10 déc.)** :
- En style réaliste, une LoRA de **style** ne sert à rien : LTX est déjà réaliste et le style ne dérive pas.
- Ce qui dérive, c'est le **visage de Léna** quand elle bouge, parle ou tourne la tête (d'où `face_fix`). On
  vise donc une LoRA d'**identité** : Léna boulangère réaliste de 1789, animée par Gemini (Veo) à partir de
  nos images.
- Le style Arcane (`peinture_arcane`), lui, dérive : une LoRA de style + identité aurait du sens plus tard,
  avec le même procédé sur des images Arcane.

**Règles pour chaque clip** :
- Un seul plan, Léna seule, format 9:16.
- Phrase obligatoire dans le prompt : « Her face, eyes, moles and hair stay exactly as in the photo. »
- Pas de musique, pas de texte.
- Varier les fonds, la lumière et les angles : la LoRA doit apprendre le visage, pas la pièce.
- On jette les clips où son visage dérive.
- La voix de Veo n'est pas celle de Léna : on entraîne sur l'image seulement.

**Procédé en deux temps, tout dans Gemini** (les images de l'application sont de moins bonne qualité : on
ne repart que du portrait de référence) :

1. **Image** : joindre les **cinq** images de `output/lora-video/a_envoyer_gemini/`, dans cet ordre :
   - pour l'identité : `identite_1_visage_face.jpg`, `identite_2_visage_trois_quarts.jpg`,
     `identite_3_sourire.jpg` et `identite_4_corps_4_vues.jpg`. Ce sont les photos sources de Léna, faites
     avec Gemini, celles avec lesquelles l'auteur obtient les meilleurs résultats ;
   - pour la tenue seulement : `tenue_lena_en_pied.png`.

   Coller ensuite le bloc commun, puis la ligne de la scène. Avant d'animer, vérifier que c'est bien son
   visage ; sinon, régénérer l'image.
2. **Vidéo** : animer l'image obtenue avec le prompt vidéo du clip.

**Images déjà faites par l'auteur (10 déc.)** :
- 1a, le selfie : `Gemini_Generated_Image_xkv7apxkv7apxkv7.jpeg` ;
- 1b, le comptoir : `Gemini_Generated_Image_p8t9sbp8t9sbp8t9.jpeg`.

Les références de Léna faites par l'application ont été supprimées de sa fiche : elles étaient moins bonnes
que celles de Gemini.

Bloc commun pour l'image :

> The first four photos show the woman whose identity you must keep: same face, same light icy-blue almond
> eyes, same small moles on her face and neck, same body. Ignore their modern clothes and the ponytail: her
> long dark-brown hair is worn loose and straight, without a cap. The fifth photo shows only her outfit; keep
> it: white linen shirt with a wide neckline and rolled-up sleeves, laced brown corset belt, mustard-ochre
> skirt, floury off-white apron. Setting: a bakery in the faubourg Saint-Antoine, Paris, 1789: wooden beams,
> a lit bread oven, loaves on wooden shelves, flour dust in the air. Photorealistic, like a still from a
> period film shot on a cinema camera, natural skin texture, no retouching. Vertical 9:16 image. She is alone
> in the frame. No text, no watermark.

Lignes de scène, une par image, et le mouvement à demander ensuite en vidéo :

| Clip | Ligne de scène à ajouter au bloc commun | Mouvement (prompt vidéo) |
|---|---|---|
| 1a | Selfie framing: she holds the phone at arm's length, her arm at the edge of the frame, face and shoulders large in the frame, looking into the lens with a teasing half smile. Morning light from a window. | Elle parle face caméra (prompt 1a ci-dessous) |
| 1b | Waist-up shot: she stands behind a wooden counter covered with loaves, hands resting on it, looking just left of the camera at someone off-screen, amused. Evening, candlelight and the glow of the oven. | Elle rit, puis devient sérieuse (prompt 1b) |
| 1c | Pas d'image à générer : utiliser `jour1_c_lena_portrait.png` tel quel. | La tête tourne (prompt 1c) |
| 2a | Waist-up shot, three-quarter view: she leans on the counter, mouth slightly open as if speaking to someone off-screen on the left. Daylight. | Elle parle, puis écoute en hochant la tête |
| 2b | Medium shot: she stands with her arms crossed, one eyebrow raised, skeptical half smile, looking off-screen right. Soft daylight. | Elle écoute, bras croisés, respire, cligne des yeux |
| 2c | Close-up of her face and shoulders, facing the camera, neutral relaxed expression. Soft window light. | Gros plan, elle dit une phrase (on voit les lèvres) |
| 3a | Full-length shot: she stands at the back of the shop, about ten steps from the camera, her whole body and the floor visible. | Elle marche vers la caméra à vitesse naturelle |
| 3b | Waist-up shot: her hands in a mound of dough on a floured table, she looks up at the camera with a smile. | Elle pétrit la pâte en parlant (les mains) |
| 3c | Waist-up shot, facing the camera: she holds a long loaf of bread in both hands in front of her. | Elle tend le pain vers la caméra |
| 4a | Medium close-up facing the camera, warm smile, by the oven. Morning light. | Elle éclate de rire |
| 4b | Waist-up shot behind the counter, serious and indignant, one palm raised above the counter. | Elle tape du plat de la main sur le comptoir et s'indigne |
| 4c | Selfie framing at night, by candlelight, face large in the frame, knowing look. | Elle conclut et fait un clin d'œil |
| 5+ | Mêmes scènes en changeant la lumière (matin, nuit) et le décor (devant la boutique, dans la rue pavée). | Mêmes mouvements |

Prompts vidéo du jour 1 :

Pour animer, l'auteur joint `src_02.jpeg`, `src_03.jpeg` et `src_04.jpeg` (les photos sources de la fiche de
Léna), plus l'image générée. Chaque prompt vidéo commence donc par cette phrase :
« The bakery picture is the first frame of the video; the three studio photos only show who she is (face,
eyes, moles, body): ignore their clothes, hairstyle and grey background. »

1a. Selfie qui parle :
   > Vertical 9:16 selfie video, one continuous shot, no cuts. The young baker from the photo holds the phone
   > at arm's length and talks straight to the camera in French, warm and teasing, with a half smile:
   > « Bonjour le faubourg ! Ce matin, le pain est chaud… mais les nouvelles, elles, sont brûlantes. »
   > Natural small head movements, she blinks, raises one eyebrow on the last word, then smiles. Slight
   > handheld shake, the camera stays at the same distance from her face. Her face, eyes, moles and hair stay
   > exactly as in the photo. Ambient sound: crackling oven, quiet bakery. No background music, no subtitles,
   > no on-screen text.

1b. Rire, puis sérieux :
   > Vertical 9:16, one continuous shot, no cuts, static camera. The baker from the photo bursts out laughing
   > at something said off-screen, shakes her head, then her face turns serious and she says in French, firm
   > and calm: « Riez, riez… mais demain, qui vous nourrira ? » Her face, eyes, moles and hair stay exactly as
   > in the photo. Ambient sound: crackling oven, distant street noise. No background music, no subtitles, no
   > on-screen text.

1c. La tête tourne (`jour1_c_lena_portrait.png`) :
   > Vertical 9:16, one continuous shot, no cuts, static camera. The woman in the photo slowly turns her head
   > to her right until we see her in profile, holds it for a second, then slowly turns back through a
   > three-quarter view to face the camera and gives a small confident smile. Then she slowly turns to the
   > other side, three-quarter view, and back again. Calm natural movement, she blinks naturally, her hair
   > moves with her head. Her face, eyes, moles and hair stay exactly as in the photo. No speech. Quiet room
   > tone. No background music, no subtitles, no on-screen text.

Pour les clips suivants, le prompt vidéo reprend la même forme : le mouvement, une réplique en français
courte (15 mots au plus), la phrase sur le visage, puis « No background music, no subtitles, no on-screen
text. ».

L'objectif est d'avoir **25 à 30 clips de Léna**.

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
