# Carnet de génération Gemini : Léna boulangère réaliste de 1789

But : des clips de Léna en mouvement pour entraîner une **LoRA vidéo d'identité** dans LTX-2.5 (son visage
reste le même quand elle parle, bouge ou tourne la tête). Le pourquoi et l'état du chantier sont dans
[DONNEES_FINE_TUNE.md](DONNEES_FINE_TUNE.md).

Quota : 3 vidéos par jour (abonnement étudiant). Les images ne comptent pas dans ce quota.

## Mode d'emploi

Tous les fichiers à joindre sont dans `output/lora/video/a_envoyer_gemini/`.

| Fichier | Contenu |
|---|---|
| `identite_1_visage_face.jpg` | photo source `src_02` : visage de face |
| `identite_2_visage_trois_quarts.jpg` | photo source `src_03` : visage de trois-quarts |
| `identite_3_sourire.jpg` | photo source `src_04` : sourire |
| `identite_4_corps_4_vues.jpg` | corps sous quatre angles |
| `tenue_lena_en_pied.png` | la tenue seulement |

**1. L'image de départ**

1. Joindre `identite_1`, `identite_2` et `identite_3`. Pour un plan en pied (où on la voit en entier), ajouter
   aussi `identite_4`. Joindre ensuite `tenue_lena_en_pied.png`.
2. Coller le **bloc image**, puis la **ligne de scène** du clip.
3. Vérifier que c'est bien son visage (yeux bleu clair, grains de beauté). Si ce n'est pas le cas, régénérer.
4. Enregistrer l'image sous le nom `img_<clip>.jpeg` (par exemple `img_2a.jpeg`) dans
   `output/lora/video/lena_gemini/`.

**2. La vidéo**

1. Joindre `identite_1`, `identite_2`, `identite_3`, puis l'image de départ.
2. Coller le prompt vidéo du clip : il est complet, il n'y a rien à ajouter.
3. Enregistrer la vidéo sous le nom `vid_<clip>.mp4` dans `output/lora/video/lena_gemini/`.

Claude vérifie ensuite chaque clip : pas de coupe, pas de dérive du visage, pas de filigrane.
Pour le visage : `python scripts/face_similarity.py output/lora/video/lena_gemini/vid_<clip>.mp4`. En dessous
d'environ 0,55, il faut regarder le clip à l'œil.

**Bloc image** (le même pour tous les clips, à coller avant la ligne de scène) :

```
The grey-background studio photos show the woman whose identity you must keep: same face, same light icy-blue almond eyes, same small moles on her face and neck, same body. Ignore their modern clothes and the ponytail: her long dark-brown hair is worn loose and straight, without a cap. The full-length photo in the baker's costume shows only her outfit; keep it: white linen shirt with a wide neckline and rolled-up sleeves, laced brown corset belt, mustard-ochre skirt, floury off-white apron. Paris, faubourg Saint-Antoine, 1789. Photorealistic, like a still from a period film shot on a cinema camera, natural skin texture, no retouching. Vertical 9:16 image. She is alone in the frame. No text, no watermark.
```

## Suivi

| Série | Clips | Fait |
|---|---|---|
| 1. Présentation | 1a selfie · 1b comptoir · 1c la tête tourne | 1a ✅ 1b ✅ 1c ✅ |
| 2. Parler et écouter | 2a · 2b · 2c | 2a ✅ |
| 3. Le corps et les mains | 3a · 3b · 3c | |
| 4. Les émotions | 4a · 4b · 4c | |
| 5. Autres lieux, autres lumières | 5a · 5b · 5c | |
| 6. Les angles du visage | 6a · 6b · 6c | |
| 7. Les selfies | 7a · 7b · 7c | |

L'objectif est d'avoir 21 clips, soit 7 jours de quota. On en refera d'autres s'il faut remplacer des clips
ratés.

---

## Série 1 : présentation

### 1a. Selfie qui parle ✅

Fait le 10 déc. : `img_1a_selfie.jpeg` et `vid_1a_selfie.mp4`.

### 1b. Rire, puis sérieux, au comptoir ✅

Fait le 10 déc. : `img_1b_comptoir.jpeg` et `vid_1b_comptoir.mp4`.

### 1c. La tête tourne (tous les angles du visage) ✅

Fait le 10 déc. : `vid_1c_tete_tourne.mp4`.

Pas d'image à générer : l'image de départ est `jour1_c_lena_portrait.png`.

```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman slowly turns her head to her right until we see her in profile, holds it for a second, then slowly turns back through a three-quarter view to face the camera and gives a small confident smile. Then she slowly turns to the other side, three-quarter view, and back again. Calm natural movement, she blinks naturally, her hair moves with her head. Her face, eyes, moles and hair stay exactly the same all along. No speech. Quiet room tone. No background music, no subtitles, no on-screen text.
```

## Série 2 : parler et écouter

### 2a. Elle parle à un client hors champ, puis l'écoute ✅

Fait le 10 déc. : `img_2a_parle_ecoute.jpeg` et `vid_2a_parle_ecoute.mp4`. Le premier fichier déposé était
une copie de 1b ; le bon clip a été retrouvé dans les téléchargements.

Ligne de scène :
```
Waist-up shot, three-quarter view: she leans on the wooden counter of her bakery, loaves on the shelves behind her, looking at someone off-screen on the left, mouth slightly open as if about to speak. Daylight from a window.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker talks to a customer off-screen on the left, amused and firm: « Une brioche ? Revenez quand vous aurez de quoi payer le pain. » Then she listens to his answer: she nods slowly, raises an eyebrow, breathes, a half smile. Natural gestures. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: quiet bakery, distant street noise. No background music, no subtitles, no on-screen text.
```

### 2b. Elle écoute, bras croisés, sans parler

Ligne de scène :
```
Medium shot: she stands in her bakery with her arms crossed, one eyebrow raised, skeptical half smile, looking off-screen to the right. Soft daylight, flour sacks behind her.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker listens to someone off-screen on the right without speaking: arms crossed, she tilts her head, raises an eyebrow, breathes out through her nose, rolls her eyes once, then nods with an ironic smile. She is alive the whole time, never frozen. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: a man's indistinct voice off-screen, quiet bakery. No background music, no subtitles, no on-screen text.
```

### 2c. Gros plan du visage qui parle

Ligne de scène :
```
Close-up of her face and shoulders, facing the camera, neutral relaxed expression, the warm glow of the bread oven blurred behind her. Soft window light on her face.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera, close-up. The baker looks straight into the camera and says in French, calm and ironic: « Ils appellent ça une réforme. Moi, j'appelle ça une miche plus petite. » Clear lip movements, small head movements, she blinks naturally, a half smile at the end. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: crackling oven. No background music, no subtitles, no on-screen text.
```

## Série 3 : le corps et les mains

### 3a. Elle marche vers la caméra (plan en pied : joindre aussi `identite_4`)

Ligne de scène :
```
Full-length shot: she stands at the back of her bakery, about ten steps from the camera, her whole body and the stone floor visible, shelves of loaves on both sides. Morning light.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker walks toward the camera at a natural pace, her skirt and apron moving with her steps, she wipes her hands on her apron, stops at waist-up distance and says in French with a smile: « Alors, qui veut du pain ? » Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: footsteps on stone, quiet bakery. No background music, no subtitles, no on-screen text.
```

### 3b. Elle pétrit la pâte en parlant

Ligne de scène :
```
Waist-up shot: her hands in a mound of dough on a floured wooden table, flour on her forearms, she looks up at the camera with a smile. Lantern and oven light.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker kneads the dough with both hands, pushing and folding it, flour puffing up, and says in French, playful: « Le secret d'un bon pain ? Du temps, de la farine… et pas d'impôt dessus. » Her hands keep a natural shape, five fingers each. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: dough slapping on wood, crackling oven. No background music, no subtitles, no on-screen text.
```

### 3c. Elle tend un pain vers la caméra

Ligne de scène :
```
Waist-up shot, facing the camera: she holds a long golden loaf of bread in both hands in front of her, behind the counter of her bakery. Warm daylight.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker holds out the loaf toward the camera with a knowing smile and says in French: « Tenez. Celui-là, le roi ne l'aura pas. » Then she pulls it back slightly and winks. Natural hand movements. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: quiet bakery, a bell on the door. No background music, no subtitles, no on-screen text.
```

## Série 4 : les émotions

### 4a. Le fou rire

Ligne de scène :
```
Medium close-up facing the camera, warm smile, standing next to the lit bread oven. Morning light.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker hears something absurd off-screen, bursts into a real fit of laughter, puts a hand on her chest, catches her breath and says in French, still laughing: « Non mais vous l'avez entendu ? » Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: crackling oven. No background music, no subtitles, no on-screen text.
```

### 4b. L'indignation

Ligne de scène :
```
Waist-up shot behind the wooden counter of her bakery, serious and indignant expression, one palm raised above the counter, a few loaves on the counter. Daylight.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker slaps her palm flat on the counter, a little flour jumps up, and she says in French, outraged but controlled: « Encore une taxe ? Sur la farine, cette fois ? » She shakes her head and crosses her arms. Natural gestures, no sudden jerky moves. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: a thump on wood, quiet bakery. No background music, no subtitles, no on-screen text.
```

### 4c. Le mot de la fin en selfie, la nuit

Ligne de scène :
```
Selfie framing at night: she holds the phone at arm's length, her arm at the edge of the frame, face large in the frame, knowing look, her bakery lit only by candles and the glow of the oven behind her.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16 selfie video, one continuous shot, no cuts. The baker talks to the camera in French, softly, like a secret between friends: « Voilà pour aujourd'hui. Gardez du pain… et ouvrez l'œil. » On the last word she winks and smiles. Slight handheld shake, the camera stays at the same distance. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: crackling oven, a distant dog barking. No background music, no subtitles, no on-screen text.
```

## Série 5 : autres lieux, autres lumières

### 5a. Elle ouvre la boutique, le matin, dans la rue

Ligne de scène :
```
Medium shot outside her bakery on a cobbled Paris street at dawn: she stands at the shop front, hands on the closed wooden shutters, the painted sign "Boulangerie" above her, soft blue morning light.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker pushes the wooden shutters open, the warm light of the shop spills onto the street, she turns to the camera, stretches a little and says in French with a smile: « Debout, le faubourg ! Le pain n'attend pas. » Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: shutters creaking, birds, a cart on cobblestones in the distance. No background music, no subtitles, no on-screen text.
```

### 5b. Elle marche dans la rue avec un panier de pains

Ligne de scène :
```
Medium shot on a busy cobbled Paris street in 1789, daylight: she walks carrying a wicker basket full of loaves on her hip, seen from a three-quarter back view, looking back over her shoulder toward the camera.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts. The camera follows her at walking pace as she walks down the street with her basket; she turns her head from profile to face the camera, smiles and says in French: « Livraison du jour. Pour Versailles, ce sera plus cher. » Passers-by in 1789 clothes in the background, slightly blurred. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: footsteps, street crowd murmur, a horse in the distance. No background music, no subtitles, no on-screen text.
```

### 5c. Dans l'arrière-boutique, à la lanterne

Ligne de scène :
```
Medium shot in the dim back room of the bakery, among stacked flour sacks, lit by a single oil lantern: she sits on a flour sack, tired, wiping her hands on her apron.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, slow push-in for two seconds, then the camera stops and stays still. The baker sighs, looks at the few sacks left, then looks up at the camera and says in French, quietly: « Plus que trois sacs. Après, on fera comment ? » The lantern flame flickers on her face. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: lantern hiss, mice scratching, silence. No background music, no subtitles, no on-screen text.
```

## Série 6 : les angles du visage

### 6a. De profil près du four, elle se tourne vers la caméra

Ligne de scène :
```
Medium close-up, side profile: she stands next to the open bread oven, looking at the fire, her face lit orange by the flames.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker watches the fire in profile for a moment, then slowly turns her head toward the camera, through a three-quarter view, and says in French with a confident half smile: « Le feu, je le tiens. Le reste du royaume, un peu moins. » The flames flicker on her face. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: roaring oven fire. No background music, no subtitles, no on-screen text.
```

### 6b. Assise sur le comptoir

Ligne de scène :
```
Medium shot, slightly low angle: she sits on the wooden counter of her bakery, legs crossed, hands on the edge of the counter, facing the camera, loaves on the shelves behind her. Warm afternoon light.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker swings one foot gently and says in French, relaxed and teasing: « Bon. On m'a demandé mon avis. Alors je vous le donne. » She leans forward a little on the last words. Natural gestures. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: quiet bakery, street noise outside. No background music, no subtitles, no on-screen text.
```

### 6c. À contre-jour devant la fenêtre

Ligne de scène :
```
Medium close-up, three-quarter view, in front of a small bakery window with soft backlight, a streak of flour on her cheek.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16, one continuous shot, no cuts, static camera. The baker notices the flour on her cheek, wipes it off with the back of her hand, laughs softly, then turns her face fully to the camera and smiles. No speech. Soft backlight from the window, dust floating in the light. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: birds outside, quiet room. No background music, no subtitles, no on-screen text.
```

## Série 7 : les selfies

### 7a. Selfie en marchant dans la rue

Ligne de scène :
```
Selfie framing on a cobbled Paris street in 1789, daylight: she holds the phone at arm's length while walking, her arm at the edge of the frame, face large in the frame, old houses and passers-by behind her.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16 selfie video, one continuous shot, no cuts. The baker walks while filming herself, the street moving behind her, and says in French, amused: « Je vous emmène voir ce que le roi appelle "la croissance". » Natural walking bounce of a handheld selfie, the camera stays at the same distance from her face. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: footsteps, street crowd, a horse cart. No background music, no subtitles, no on-screen text.
```

### 7b. Selfie qui chuchote un secret

Ligne de scène :
```
Selfie framing, very close: she holds the phone at arm's length in a corner of her bakery, leaning toward the lens with a conspiratorial look, candlelight.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16 selfie video, one continuous shot, no cuts. The baker glances over her shoulder to check nobody is listening, then leans toward the camera and whispers in French: « Ne le répétez pas… mais le boulanger d'en face met de la sciure. » She puts a finger on her lips and smiles. Slight handheld shake. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: whisper, crackling candle. No background music, no subtitles, no on-screen text.
```

### 7c. Selfie au réveil du four, avant l'aube

Ligne de scène :
```
Selfie framing before dawn: she holds the phone at arm's length, sleepy face, a few strands of hair loose on her face, the oven being lit behind her, dark blue light from the window.
```
Prompt vidéo :
```
The picture of her in costume is the first frame of the video; the grey-background studio photos only show who she is (face, eyes, moles, body): ignore their clothes, hairstyle and background. Vertical 9:16 selfie video, one continuous shot, no cuts. The baker yawns, pushes her hair back from her face, then smiles at the camera and says in French, still sleepy: « Quatre heures du matin. Le roi dort. Nous, on fait son pain. » Slight handheld shake, the camera stays at the same distance from her face. Her face, eyes, moles and hair stay exactly the same all along. Ambient sound: first crackles of the fire, a rooster far away. No background music, no subtitles, no on-screen text.
```
