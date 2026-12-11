# Carnet de génération Gemini : Marine Le Pen en costume de 1789

But : des clips de Marine Le Pen qui parle et bouge, pour entraîner une **LoRA vidéo d'identité** dans
LTX-2.5, comme celle de Léna (voir [DONNEES_FINE_TUNE.md](DONNEES_FINE_TUNE.md)). Dans l'épisode « Le
Planning de la Cour », sa bouche et son visage bougent mal : LTX ne la connaît pas, et la synchronisation des
lèvres part d'une bouche mal dessinée. Les clips insistent donc sur **la parole** (gros plans, plusieurs
émotions), puis sur les mouvements de tête et les angles.

Quota : 3 vidéos par jour. 15 clips, soit 5 jours.

**Attention : Gemini peut refuser.** Google bloque souvent les vidéos réalistes de personnalités politiques
réelles. Si le premier clip est refusé, inutile d'insister : l'autre source, gratuite et sans quota, est
décrite à la fin (des extraits de ses vraies interviews).

## Mode d'emploi

Les fichiers à joindre sont dans `output/lora/video/a_envoyer_gemini_lepen/` :

| Fichier | Contenu |
|---|---|
| `identite_1_visage_face.jpg` | photo : visage de face |
| `identite_2_trois_quarts_parle.jpg` | photo : trois-quarts, en train de parler |
| `identite_3_sourire.jpg` | photo : sourire |
| `identite_4_profil.jpg` | photo : profil |
| `depart_*.jpg` | les images de départ, en costume (dessinées par Klein pour l'épisode) |

Pour chaque clip :

1. Joindre `identite_1`, `identite_2`, `identite_3` et `identite_4`, puis l'image de départ indiquée.
2. Coller le prompt vidéo du clip : il est complet.
3. Enregistrer la vidéo sous le nom `vid_<clip>.mp4` dans `output/lora/video/lepen_gemini/`.

Claude vérifie ensuite chaque clip : pas de coupe, pas de dérive du visage, pas de filigrane, et la
ressemblance avec `python scripts/face_similarity.py <clip> --refs <ses photos>`.

Chaque prompt commence par la même phrase, qui dit à Gemini quoi prendre dans chaque image :

```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background.
```

## Suivi

| Série | Clips | Fait |
|---|---|---|
| 1. Parler face caméra | 1a · 1b · 1c | |
| 2. Les émotions | 2a · 2b · 2c | |
| 3. Le corps et la tête | 3a · 3b · 3c | |
| 4. Écouter, réagir | 4a · 4b · 4c | |
| 5. Autres lumières, autres angles | 5a · 5b · 5c | |

---

## Série 1 : parler face caméra

### 1a. Gros plan, elle s'emporte (`depart_gros_plan.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera, close-up. The woman looks straight into the camera and gets angry, in French, with a low, slightly husky voice: « Non mais c'est n'importe quoi ! On ne me fait pas attendre, moi. » Clear and precise lip movements on every word, frowning, small head shakes, she blinks naturally. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet bakery. No background music, no subtitles, no on-screen text.
```

### 1b. Plan taille, elle explique calmement (`depart_plan_taille.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. Holding her cat, the woman explains to someone off-screen, calm and self-assured, in French with a low steady voice: « C'est très simple. D'abord la campagne, ensuite on verra le reste. » She makes a small gesture with her free hand, nods once at the end. Clear lip movements, natural blinking. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet bakery, distant street. No background music, no subtitles, no on-screen text.
```

### 1c. Ironique, avec un demi-sourire (`depart_sourire.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman speaks slowly and ironically to the camera, in French, a half smile: « Des leçons de morale ? Oh, j'adore ça, moi, les leçons de morale. » She raises her eyebrows, tilts her head, ends with a short low chuckle in the throat. Clear lip movements. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet room. No background music, no subtitles, no on-screen text.
```

## Série 2 : les émotions

### 2a. Elle éclate de rire (`depart_sourire.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman hears something funny off-screen and bursts into a big, deep, throaty laugh, her head thrown slightly back, her shoulders shaking, then she calms down, wipes the corner of her eye and smiles at the camera. Her face, eyes and hair stay exactly the same all along. No speech. Ambient sound: quiet bakery. No background music, no subtitles, no on-screen text.
```

### 2b. Elle parle à son chat d'une voix sucrée (`depart_plan_rapproche_chat.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman looks down at the fluffy cat in her arms and suddenly talks to it in a very soft, sugary voice, in French: « Oh, mon bébé... Tu as faim ? Maman est là. » She strokes its head, then looks up at the camera and her face turns serious again. Clear lip movements. Her face, eyes and hair stay exactly the same all along. Ambient sound: the cat purring. No background music, no subtitles, no on-screen text.
```

### 2c. L'indignation (`depart_gros_plan.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera, close-up. The woman is outraged, in French, her voice rising: « Le quatre mars ? Juste avant le premier tour ? Mais vous plaisantez ! » Wide eyes, raised eyebrows, then she presses her lips together and shakes her head. Clear lip movements on every word. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet bakery. No background music, no subtitles, no on-screen text.
```

## Série 3 : le corps et la tête

### 3a. La tête tourne, tous les angles (`depart_gros_plan.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman slowly turns her head to her right until we see her in profile, holds it for a second, slowly turns back through a three-quarter view to face the camera with a small confident smile, then turns to the other side and back again. Calm natural movement, her blond hair moves with her head, natural blinking. Her face, eyes and hair stay exactly the same all along. No speech. Quiet room tone. No background music, no subtitles, no on-screen text.
```

### 3b. Elle entre par la porte et avance (`depart_porte.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. Holding her cat, the woman walks into the bakery at a firm pace, her heavy gown moving with her steps, stops in front of the camera at waist-up distance and says in French, annoyed: « Bon. Il faut qu'on parle. » Her face, eyes and hair stay exactly the same all along. Ambient sound: footsteps on stone, the door creaking. No background music, no subtitles, no on-screen text.
```

### 3c. En pied, elle parle avec les mains (`depart_en_pied.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. Standing in the bakery, the woman talks to someone off-screen on the left with wide hand gestures of her free arm, in French, confident: « On a besoin d'un agenda optimisé. C'est une question d'organisation. » She shifts her weight, turns slightly toward the camera at the end. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet bakery. No background music, no subtitles, no on-screen text.
```

## Série 4 : écouter, réagir

### 4a. Elle écoute en hochant la tête (`depart_plan_taille.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman listens to someone off-screen on the right without speaking: she nods slowly, narrows her eyes, purses her lips, breathes out through her nose, then gives a skeptical half smile. She is alive the whole time, never frozen. Her face, eyes and hair stay exactly the same all along. Ambient sound: a young woman's indistinct voice off-screen. No background music, no subtitles, no on-screen text.
```

### 4b. Surprise, puis sourire satisfait (`depart_sourire.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman is surprised by something off-screen: her eyes widen, her mouth opens slightly, then she recovers, smiles with satisfaction and says softly in French: « Ah. Eh bien voilà. » Clear lip movements. Her face, eyes and hair stay exactly the same all along. Ambient sound: quiet room. No background music, no subtitles, no on-screen text.
```

### 4c. Elle soupire et lève les yeux au ciel (`depart_plan_rapproche_chat.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman sighs loudly, rolls her eyes toward the ceiling, shakes her head slowly while stroking her cat, then looks back at the camera, unimpressed. No speech. Her face, eyes and hair stay exactly the same all along. Ambient sound: a long sigh, the cat purring. No background music, no subtitles, no on-screen text.
```

## Série 5 : autres lumières, autres angles

### 5a. Gros plan de trois-quarts à la bougie (`depart_gros_plan.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts. The light dims to warm candlelight as the camera slowly moves around her to a three-quarter view. She speaks in French, low and confidential: « Entre nous... ce procès, c'est une formalité. » Clear lip movements, natural blinking. Her face, eyes and hair stay exactly the same all along. Ambient sound: candle flame, quiet night. No background music, no subtitles, no on-screen text.
```

### 5b. De profil, à la fenêtre (`depart_plan_taille.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, static camera. The woman turns to look out of the bakery window, her face in profile in soft daylight, and says in French, thoughtful: « Quand un pays va mal, il faut quelqu'un de solide. » Then she turns her head back toward the camera. Clear lip movements. Her face, eyes and hair stay exactly the same all along. Ambient sound: distant street noise of 1789 Paris, horses. No background music, no subtitles, no on-screen text.
```

### 5c. Contre-plongée, elle harangue une foule hors champ (`depart_en_pied.jpg`)
```
The picture of her in costume is the first frame of the video; the four photos only show who she is (face, eyes, hair, age, voice of a woman in her late fifties): ignore their clothes, microphones and background. Vertical 9:16, one continuous shot, no cuts, low-angle camera. The woman raises her free arm and addresses a crowd off-screen, in French, with her powerful rally voice: « Mes chers amis ! Le peuple de France ne se laissera pas faire ! » She pauses for the applause, smiles, nods. Clear lip movements. Her face, eyes and hair stay exactly the same all along. Ambient sound: a crowd cheering off-screen. No background music, no subtitles, no on-screen text.
```

---

## Si Gemini refuse : ses vraies interviews

Une source plus fidèle encore, sans quota : **des extraits de ses vraies vidéos** (interviews, discours, débats)
téléchargés avec yt-dlp. On garde seulement les passages de 3 à 5 s où elle est seule à l'image et parle, de
face, de trois-quarts et de profil. C'est exactement ce dont la LoRA a besoin pour sa bouche : de vrais
mouvements de lèvres sur de vrais mots. Claude peut préparer 25 à 30 segments, les vérifier avec
`face_similarity.py` et les légender. Seul l'habit n'est pas celui de 1789, ce qui ne gêne pas une LoRA
d'identité, comme les clips de l'influenceuse pour Léna.
