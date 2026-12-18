# AnimStudio : journal de bord

Projet d'apprentissage : fabriquer de courtes séries satiriques verticales (TikTok) entièrement par IA,
sur un seul PC, sans service payant. Ce journal garde les étapes, ce qu'on a découvert et ce qui l'a
réglé. Le plus récent est en bas de chaque section.

## En bref (pour présenter le projet)

- **Le problème** : un épisode de 60 à 90 s demande un scénario, des personnages reconnaissables d'un
  plan à l'autre, des voix, du son et un montage. À la main, c'est des jours. Avec les services en
  ligne, c'est cher et on ne contrôle rien.
- **La solution** : une application web locale qui enchaîne des agents et des modèles ouverts, avec un
  humain qui valide chaque étape. Un pseudo-scénario devient un épisode monté.
- **La machine** : une tour Ubuntu avec une RTX 3090 (24 Go). Tout tourne dessus, coût par épisode : 0 €.
- **Ce que ça apprend** : choisir et faire cohabiter des modèles sur une seule carte graphique, mesurer
  la qualité au lieu de la juger à l'œil, et transformer des règles de mise en scène en vérifications
  automatiques.

## La chaîne actuelle

```
pseudo-scénario
 → agent scénario (Gemma 4 31B, local) : analyse, bible, 3 accroches, découpage en scènes
   + vérifications automatiques (durées, casting, cadrage, caméra, images de fin)
 → metteur en scène (même modèle) : cadrage, jeu, caméra, scène par scène ; puis il regarde l'image
 → images de scène : FLUX 3 klein + LoRA du personnage quand il est seul, sinon jusqu'à 10 images
   de référence partagées ; retouche automatique des petits visages
 → voix : Qwen3-TTS qui clone la voix de chaque personnage (Léna : sa vraie voix des épisodes 1 et 2)
 → vidéo : LTX-2.5 (704x1280) autour de la voix imposée
 → lèvres : LatentSync 1.6, une passe par personnage qui parle
 → ambiance et bruitages : MMAudio, à partir du texte seulement
 → mixage et montage (ffmpeg), sous-titres, bouton « Télécharger le film »
```

## Étapes

| Date | Étape |
|---|---|
| nov. 2026 | Prototype sur services en ligne (RunPod, Seedance, Seedream, Minimax) et banc d'essai des voix. |
| 30 nov. | Passage au 100 % local sur la tour : plus aucun service payant. |
| 3 déc. | Banc d'essai des modèles d'image : FLUX 3 klein fait le moins d'erreurs. LTX-2.5 « dev » est plus stable que la version rapide. |
| 4-8 déc. | LoRA par personnage (ai-toolkit), style réaliste « 1789 », agent d'actualité, metteur en scène, décors fixes et axes de caméra. |
| 8 déc. | Images de fin et plans enchaînés ; Gemma 4 31B remplace Mistral (meilleur français, voit les images). |
| 8-9 déc. | Épisode 4 : voix refaites, planches de personnages, LoRA v2 de Léna, retouche des petits visages, épisode régénéré. |
| 9 déc. | Retour de visionnage, épisode jugé impubliable : nouvelles règles de caméra et de jeu, synchronisation des lèvres. |

## Découvertes et solutions

### Voix

- **Voix native de LTX** : métallique. → On génère la voix à part et on l'impose à LTX.
- **Chatterbox** (premier TTS local) : bruit de fond, accent québécois, mots avalés. → Banc d'essai avec
  transcription automatique (Whisper) : **Qwen3-TTS comprend 99 % des mots contre 87 % pour Chatterbox**.
  Adopté.
- **Voix de Léna trop générique** : elle était clonée sur une voix de synthèse. → Clonée sur sa vraie voix,
  extraite de l'intro de l'épisode 2 (séparation voix / fond avec Demucs).
- **Mots coupés au montage** : le tri des prises coupait des mots. → On garde la prise entière et on ne
  retire que les silences.
- **Voix trop rapides** : le montage accélérait tout de 20 %. → Vitesse normale.

### Son

- **MMAudio inventait des voix** (du charabia sous les vraies répliques, vu à la transcription) : il
  regardait les lèvres bouger. → Il travaille à partir du texte seulement, avec un prompt négatif
  (« voix, parole… »), et l'ambiance est mise à un niveau fixe (−30 LUFS), sous la voix.

### Personnages et images

- **Visages trop identiques aux photos de départ**, et le LoRA de Léna n'était pas utilisé quand elle
  n'était pas seule. → Règle : personnage seul = son LoRA ; à plusieurs = le maximum d'images de
  référence, réparti à parts égales entre les personnages (jusqu'à 10).
- **Pas assez de vues par personnage** → Planches de 10 vues (face, trois quarts, profil, dos, en pied,
  rire, colère, surprise, moue, lassitude), générées puis triées à l'œil. Exemple d'écart : 3 vues de
  Mélenchon rejetées pour une troisième main.
- **LoRA de Léna v2** : 43 images (36 photos + 7 vues de planche), 2 000 pas, environ 70 min de nuit.
- **Petits visages déformés** (plan à deux, personnage à la porte) → Retouche automatique : on détecte
  chaque visage petit (YuNet), on reconnaît le personnage (SFace contre ses références), on recadre, on
  le redessine 4 fois plus grand avec son LoRA, puis on le recolle avec un masque ovale flou. Si le
  visage a bougé ou changé de taille au redessin, on garde l'original.
- **Plans larges sur les répliques** : les visages deviennent illisibles sur téléphone. → Le découpage
  est refusé s'il met un plan large sur une réplique. Le modèle d'image dessine parfois en pied malgré
  « plan moyen » : on précise « cadré à la taille, visages grands ».

### Vidéo et mise en scène (retour du 9 déc.)

Ce qu'on voyait, et la cause trouvée dans les textes du découpage :

| Ce qu'on voyait | Cause | Solution |
|---|---|---|
| Zoom brutal (scène 4) | Le découpage écrivait « fast push-in » | Caméra fixe ou lente pendant une réplique ; « fast » est réécrit en « slow » automatiquement |
| Gros plan de 0,3 s à la fin (scène 3) | Image de fin en gros plan alors que le plan partait large : LTX y saute dans les dernières images | Une image de fin n'est jamais plus serrée que le départ ; un gros plan devient une scène à part, avec une coupe |
| Mélenchon disparaît puis revient (scène 6) | L'image de fin ne contenait plus tous les personnages | L'image de fin garde tous ceux qui sont à l'image (vérifié) |
| Léna figée quand Macron parle (scène 2) | Le découpage écrivait « remains still » | Ceux qui écoutent réagissent (hochement, regard, respiration) ; « remains still » est réécrit automatiquement |
| Lèvres pas synchro, ou personne ne parle | LTX entend la voix mais ne sait pas qui parle quand ils sont plusieurs | LatentSync redessine la bouche après coup (voir plus bas) |

- **Coupes inventées par LTX** : chez nous, un plan = une génération. Une coupe que LTX inventerait
  casserait le trajet vers l'image de fin et l'enchaînement avec la scène suivante. → Chaque prompt
  vidéo contient « Single continuous shot, no cuts. », la formule recommandée par Black Forest Labs.
- **Répliques trop longues** : la règle était 2,5 mots par seconde, sans plafond par réplique. → Une
  réplique fait 12 mots au plus (conseil de BFL, environ 2 mots par seconde) : meilleur rythme, et le
  sous-titre se lit d'un coup d'œil. Le découpage est refusé au-delà de 15 mots (marge, car le modèle
  n'a qu'une relance). Les répliques de l'épisode 4 font de 7 à 14 mots.
- **Leçon** : écrire une règle dans le prompt ne suffit pas, le modèle de langage l'oublie. Chaque règle
  importante a maintenant une **vérification automatique** qui renvoie le découpage avec le problème
  précis. Et quand une correction est mécanique (un mot à changer), on la fait nous-mêmes : le modèle
  n'a droit qu'à une relance.
- **Bug trouvé au passage** : vider l'image de fin d'une scène dans l'interface laissait l'ancienne image
  branchée sur la vidéo. Corrigé.

### Synchronisation des lèvres (LatentSync 1.6)

- **Choix** : LatentSync 1.6 (ByteDance ; code Apache 2.0, poids OpenRAIL++, environ 18 Go de mémoire
  carte), le plus net des outils ouverts. MuseTalk (MIT) est l'alternative plus rapide.
- **Une passe par personnage qui parle**, avec une piste qui ne contient que ses répliques : sa bouche
  reste fermée pendant que l'autre parle.
- **Problème** : LatentSync redessine toujours le plus grand visage de l'image. Un recadrage fixe ne marche
  pas : les visages bougent, la caméra avance, un plan peut finir en gros plan. → L'application suit le
  visage de celui qui parle image par image (reconnaissance faciale), et LatentSync redessine le visage le
  plus proche de ce suivi.
- **Robustesse** : une image où le visage n'est pas trouvé (tête tournée) garde son image d'origine au lieu
  d'arrêter tout le plan.
- **Mesure** : environ 2 min de calcul pour un plan de 8 s.
- **Visage de trois quarts non reconnu** (scène 3 : Léna reconnue sur la moitié des images seulement, donc
  ignorée). → Reconnaissance par élimination : si tous les autres visages sont reconnus et qu'il en reste
  un seul, c'est celui de la personne qui parle.
- **Vérifié sur les exemples** : la bouche bouge pendant la réplique et se ferme après (Léna en scène 3,
  Mélenchon en scène 6, Macron en scènes 2 et 4).

### Vidéos d'exemple (9 déc. au soir)

Scènes 2, 3, 4 et 6 refaites avec les nouvelles règles (environ 15 min par scène sur la tour) :

- **Scène 2** : Macron entre en marchant, Léna croise les bras et réagit, la caméra avance doucement.
- **Scène 3** : lente avancée, les deux restent à l'image, Léna parle bien.
- **Scène 4** : plus de zoom brutal, mais l'avancée lente continue après la réplique et finit très serrée.
- **Scène 6** : Mélenchon parle bien, mais l'avancée vers lui sort Léna et Macron du cadre.
- **Reste à régler** : une avancée lente reste une avancée. Si elle dure tout le plan, elle finit trop
  serrée ou fait sortir les autres personnages.
- **Incident** : manque de mémoire carte quand Ollama restait chargé pendant les lèvres. → Ollama est
  déchargé avant chaque passe.

### Modèles concurrents et fine-tuning (10 déc.)

- **Comparatif** : FLUX 3.1 Video, Black Falcon, Seedance, Kling et Wan 3.0 sont fermés (API payante). MAGI-2
  Preview (114 Md de paramètres) et MiniMax H3 (licence qui exclut l'UE) ont des poids ouverts, mais ils sont
  inutilisables ici. → LTX-2.5 reste notre modèle vidéo.
- **Idée retenue d'après la doc BFL** : écrire « Single continuous shot, no cuts. » dans chaque prompt vidéo,
  pour qu'un plan reste une seule prise.
- **Plan de fine-tuning** : une LoRA vidéo LTX sur des clips choisis (vidéos Gemini), un journal des
  corrections de l'auteur pour fine-tuner plus tard les agents, et des clips populaires analysés. Le détail
  et l'état d'avancement sont dans [DONNEES_FINE_TUNE.md](DONNEES_FINE_TUNE.md).
- **LoRA de style ou d'identité ?** En réaliste, LTX ne dérive pas de style : une LoRA de style ne servirait
  à rien. Ce qui dérive, c'est le visage de Léna en mouvement. → On prépare une LoRA d'**identité**, avec des
  clips Gemini animés à partir d'images Gemini, faites elles-mêmes à partir des photos sources de Léna. Les
  images de l'application sont moins bonnes comme point de départ.
- **Premiers clips Gemini (10 déc.)** : l'image est faite par Gemini à partir des photos sources de Léna,
  puis Gemini l'anime. Les deux clips font 10 s, sans coupe, et le visage reste stable : la qualité est bien
  au-dessus de nos prises LTX. Le carnet de 21 clips à générer est dans
  [GEMINI_A_GENERER.md](GEMINI_A_GENERER.md).
- **Rangement** : la documentation est regroupée dans `docs/` (journal, fine-tuning, carnet Gemini,
  archives) et `output/` est rangé par thème (épisodes, personnages, voix, LoRA, bancs d'essai, archives).
- **Incident** : des images supprimées à la main restaient citées dans la fiche de Léna. → Elles ont été
  retirées par la bibliothèque, qui garde l'historique des versions.

### Mise en scène « réseaux » (10 déc.)

Trois vidéos de référence, choisies par l'auteur, ont été analysées plan par plan
([REFERENCES_MISE_EN_SCENE.md](REFERENCES_MISE_EN_SCENE.md)). Ce qui en ressort, et qui est maintenant dans
le découpage et le metteur en scène :

- **Un plan toutes les 2 à 3,5 s** : nouveau rythme « Nerveux (réseaux) », par défaut pour les nouveaux
  projets. Une réplique courte de 4 à 8 mots ou une action par plan.
- **Un ou deux personnages à l'image** : c'est aussi ce qui rend possible une LoRA par personnage, puisqu'on
  n'empile jamais deux visages.
- **Des inserts** : environ un plan sur quatre est un gros plan d'objet, sans personnage. Cela coûte peu et
  ne peut pas rater un visage.
- **Un accessoire symbole et un gag récurrent**, qui revient deux ou trois fois dans l'épisode.
- **Un carton de lieu et de date** : il est incrusté au montage, et non dessiné dans l'image, car les
  modèles écrivent mal. Le nouveau champ `card` d'une scène est modifiable dans l'interface et brûlé en haut
  de l'image par `finish_episode.py`.

### Test de la chaîne actualité → metteur en scène (10 déc.)

- **Chaîne testée** : 90 titres du jour, 3 idées, l'idée retenue enrichie des commentaires YouTube les plus
  aimés, puis le scénario, le découpage au rythme « nerveux » et le metteur en scène, le tout avec Gemma en
  local. Résultat : 21 plans de 2 à 4 s, un seul personnage par plan, un champ / contrechamp porte ↔
  comptoir, le carton « BOULANGERIE DE LÉNA, PARIS, 1789 » en scène 2, des inserts et le selfie final.
- **Retour de l'auteur : le langage était trop « 1789 »** (« certificat de bonnes mœurs », « mitron », « la
  Duchesse de Montretout »), et personne ne comprend. La consigne d'univers demandait de traduire
  l'actualité en vocabulaire d'époque. → Seuls les costumes et les décors sont de 1789. On parle le français
  d'aujourd'hui, avec les mots de l'actualité et les vrais noms : le décalage fait rire. Les idées suivantes
  parlaient déjà de « conflit d'agenda » et de « liker ».
- **Défauts trouvés et corrigés** :
  - Gemma laissait l'axe de caméra vide sur une vingtaine de plans, et le découpage entier était rejeté.
    → Le champ est obligatoire, et un axe manquant est complété (celui du plan précédent dans le même
    lieu).
  - Un insert montrait des menottes à la ceinture d'une personnalité réelle : un fait inventé. → Règle :
    aucun objet qui accuse d'un fait non rapporté.
  - Le gag récurrent du scénario (l'affiche « CASIER VIERGE EXIGÉ ») n'était montré qu'une fois. → Le
    découpage doit reprendre l'accessoire du scénario à chaque retour du gag.
- **Reste à surveiller** : des répliques en double (« C'est n'importe quoi ! ») et une chute affaiblie en la
  découpant en plans de 3 s. Le metteur en scène réclame aussi souvent un travelling avant sur des plans
  qu'on veut fixes.

### LoRA vidéo de Léna sur la tour (10 déc.)

- **Première LoRA vidéo LTX-2.5 entraînée en local**, sans louer de carte : 25 segments de 3,4 s, tirés des
  clips Gemini et des clips de l'influenceuse qui lui ressemblent le plus. Les légendes sont écrites par
  Gemma, qui regarde 3 images de chaque segment.
- **Le défi, c'est la mémoire** : un modèle de 22 Md de paramètres et un encodeur de texte de 12 Md, sur une
  carte de 24 Go avec 30 Go de mémoire vive. Il a fallu sept essais, chacun surveillé par un garde-fou qui
  arrête tout avant que la machine ne sature. Les solutions : le modèle en mémoire vive, passé sur la carte
  couche par couche ; l'encodeur de texte utilisé une fois puis libéré ; aucune copie inutile.
- **Résultat** : 6,7 s par pas, soit environ 4 h pour 2000 pas, lancées pour la nuit.

### Test de la LoRA vidéo (nuit du 10 au 11 déc.)

- **Protocole** : 23 vidéos de 5 s, avec le même prompt et la même graine, sans puis avec la LoRA. Les images
  de départ sont dessinées par Klein, dont deux nouvelles où le visage de Léna n'est pas visible (de dos, de
  profil) : quand elle se retourne, c'est le modèle vidéo qui doit inventer son visage. Un outil mesure ensuite
  la ressemblance avec ses photos (de 0 à 1 ; ses vrais clips Gemini obtiennent 0,76 à 0,79).
- **La LoRA marche**, et elle se pose sur le modèle quantifié de ComfyUI sans rien changer :
  | Plan | Sans LoRA | Avec LoRA |
  |---|---|---|
  | Texte seul, sans image de départ | 0,22 | 0,53 |
  | Léna de dos qui se retourne (mode rapide) | 0,39 | 0,53 |
  | Léna de dos qui se retourne (recette complète) | 0,30 | **0,63** |
  | Léna de profil (recette complète) | 0,48 | 0,62 |
  Sans LoRA, LTX invente une autre femme (peau claire, autres traits) dès qu'elle tourne la tête ; avec, on
  retrouve son teint hâlé, ses cheveux et ses traits.
- **Pleine force (1,0) plutôt que 0,6**, et l'entraînement n'a pas été trop loin : les sauvegardes des pas
  500, 1000 et 1500 donnent 0,49, 0,52 et 0,59.
- **Défaut** : la LoRA ajoute des voitures modernes derrière les fenêtres (les clips d'entraînement sont
  filmés dans le Paris d'aujourd'hui). Le modèle de base en met déjà un peu. Elles sont ajoutées au prompt
  négatif de LTX, qui ne joue qu'avec la recette complète.
- **Dans l'application** : la LoRA n'est utilisée que sur les plans où Léna est seule, sinon son visage
  déteint sur les autres. Le découpage en plans d'un seul personnage la rend donc utilisable presque partout.
- Planches et vidéos côte à côte : `output/lora/lena_video/test_v1/comparaisons/`.

### Épisode « Le Planning de la Cour » produit en une nuit (11 déc.)

- **Toute la chaîne a tourné seule pendant la nuit**, en local et gratuitement : 21 images Klein (1 h 25),
  16 répliques en voix clonée par Qwen avec 3 prises chacune (5 min), puis 21 plans LTX en recette complète
  avec la LoRA de Léna, les lèvres synchronisées et les bruitages (2 h 40), et enfin le montage.
- **Une vraie voix pour Marine Le Pen** : 14 s extraites d'une de ses interviews sur YouTube (sans musique,
  vérifié avec Demucs), qui servent de référence au clonage de voix.
- **Plans courts, un seul personnage** : 60 s pour 21 plans, de 2 à 4,7 s chacun, soit environ 2,9 s en
  moyenne. Pour y arriver, les silences autour des répliques passent de 0,8 + 1,2 s à 0,3 + 0,6 s (option
  `--pace nerveux`), et les inserts sans réplique ont leur propre durée.
- **Résultat de la LoRA vidéo dans l'épisode** : sur les plans où Léna est seule, la ressemblance est de 0,65 à
  0,76, quasiment au niveau de ses clips Gemini. C'est un effet direct du découpage en plans d'un seul
  personnage : la LoRA n'est posée que là où elle ne peut pas déteindre sur quelqu'un d'autre.
- **Vérifications** : la transcription automatique du film retrouve les 16 répliques. Les plans muets font
  « halluciner » Whisper (« Sous-titres réalisés par la communauté d'Amara.org »), un défaut connu de
  Whisper face au silence : il n'y a aucune voix fantôme dans le film.
- **À revoir** : les menottes de la fiche de Marine Le Pen se voient sur presque tous ses plans.

### Retour de l'auteur sur « Le Planning de la Cour » (11 déc.)

Verdict : la LoRA de Léna est très bonne. Cinq défauts relevés, cinq causes trouvées :

- **Bouches qui buggent en scène 11** : Léna y est avec le livreur, un figurant absent du casting. Pour la
  synchronisation des lèvres, tout visage d'une scène à un seul personnage était ce personnage, et elle a pris
  le plus grand, celui du livreur. Désormais, entre plusieurs candidats, elle prend le visage le plus proche
  des photos du personnage (test ajouté).
- **Le livreur change de tête entre les scènes 11, 12 et 13** : un figurant sans fiche est réinventé à chaque
  image. Il a maintenant sa fiche (son gros plan de la scène 12 et sa silhouette de la scène 11) et il est au
  casting de ces trois scènes.
- **Marine Le Pen commence ses phrases par « Et »** : la voix de référence commençait au milieu d'une phrase
  (« parce que… »), et Qwen prolongeait l'enchaînement. Le choix des prises écarte aussi une prise qui
  commence par un mot absent du texte.
- **Sa voix est monotone** : une seule référence, au ton d'interview. Il y en a maintenant cinq, tirées de
  vraies vidéos : colère (Assemblée), ironie, amusée, posée, meeting. Chaque réplique prend celle de son
  émotion. Mesure : la voix varie de 2,2 à 3,7 demi-tons au lieu de 1,1 à 1,8. Deux références enregistrées à
  voix projetée (meeting, Assemblée) donnaient une voix trop aiguë (jusqu'à 340 Hz contre 170 Hz pour sa voix
  posée) : elles sont écartées pour les répliques calmes.
- **Un bourdonnement derrière les voix** : ce n'était pas la voix, mais l'ambiance de MMAudio, dont la
  moitié de l'énergie était un grondement sous 150 Hz. Sur les plans sans réplique, le mixage la remontait au
  niveau d'une voix (−19 dB). Le grave est coupé, et l'ambiance d'un plan muet reste au niveau qu'elle a sous
  les voix (−35 dB). La commande `remix` remixe le son d'un épisode sans refaire les vidéos.
- **Bouches floues de Marine Le Pen** : LatentSync redessine le bas du visage en basse résolution, et LTX ne
  connaît pas son visage. Une LoRA vidéo, comme pour Léna, doit l'aider : le lot de clips est préparé dans
  [GEMINI_MARINE_LEPEN.md](GEMINI_MARINE_LEPEN.md).
- **Mon erreur du jour** : une commande ffmpeg sans durée a écrit 12,7 Go de silence dans `/tmp`, qui est en
  mémoire vive. Les processus suivants, et ComfyUI, ont été tués faute de mémoire. Leçon : toujours borner
  une source générée (`anullsrc`) par `-t` placé avant elle.

### Le montage : couper sur les mots (11 déc., après-midi)

L'auteur trouvait ses propres montages, faits à la main, meilleurs que le nôtre (« ça fait cut cut, parole
contre parole »). Mesure avec Whisper, plan par plan, sur deux de ses vidéos et sur l'épisode :

| | Du raccord au 1er mot | Du dernier mot au raccord | Temps parlé |
|---|---|---|---|
| Montage à la main (« 72 heures ») | 0,05 s | 0,09 s | 84 % |
| Montage à la main (« Le roi s'en va ») | 0,37 s | 0,07 s | 61 % |
| Notre épisode | 0,22 s | **0,82 s** (jusqu'à 1,5 s) | 47 % |
| Notre épisode, coupé sur les mots | 0,10 s | 0,06 s | 66 % |

- **La cause** : ce n'était pas la longueur des plans, mais le silence après chaque réplique. Le script de
  finition garde des marges autour des répliques, LTX arrondit la durée du clip à 8 images, puis le film
  colle les clips entiers. Chaque réplique finissait donc par une seconde de vide avant la coupe.
- **La solution** : `film --cut serre` coupe chaque plan 0,05 s avant son premier mot et 0,2 s après le
  dernier (un plan muet : 1,8 s au plus), sans rien régénérer. L'épisode passe de 57,7 s à 36,5 s ; l'auteur
  valide ce montage.
- **Ce qui reste** : le ping-pong d'une réplique courte par plan. Dans les montages à la main, un plan porte
  une à trois phrases du même personnage, ou un échange rapide à deux dans le même cadre : c'est au
  découpage du metteur en scène de le faire.
- **Lèvres** : LatentSync 1.6 tourne déjà dans sa meilleure version (512 px). Comparatif sur un gros plan de
  Marine Le Pen : 40 étapes de calcul au lieu de 20 donnent une bouche plus nette (validé par l'auteur, c'est
  le réglage par défaut) ; couper DeepCache ou forcer le guidage double le temps sans gain visible.
- **« Gléna »** : dans la prise choisie, le « L » de « Léna » traînait. Six nouvelles prises, dont une dit
  bien « Léna » dans sa tessiture (207 Hz) ; une autre, à 309 Hz, était trop aiguë.
- **Musique** : l'auteur l'ajoutera dans TikTok (la bibliothèque de sons TikTok n'est accessible que dans
  l'application).
- **LTX en 1080p** : jusqu'ici, LTX calculait en 352×640 puis doublait en 704×1280, et le film agrandissait
  en 1080×1920 sans ajouter de détail. Test sur le même gros plan en vrai 1088×1920 (`--res 1080p`) : la peau,
  les yeux et les cheveux sont nettement plus fins, mais il faut 11 min de LTX pour 3 s, alors qu'un plan
  complet en 720p (vidéo, lèvres, son) en prend 3. Raisonnable avec moins de plans, plus longs.
- **Pas de titre en gros sur l'image** : le carton de lieu devient une petite étiquette en papier, en bas à
  gauche (« Boulangerie de Léna, Paris, 1789 »).
- **Ce qui fait marcher les parodies politiques** : analyse de quatre courts métrages choisis par l'auteur
  (de 5 000 à 3,2 millions de vues), dans [ANALYSE_REFERENCES.md](ANALYSE_REFERENCES.md). En résumé : des
  phrases entières au parler de tous les jours, toute l'idée d'un personnage dans un même plan, des blagues
  tirées de la vraie personne, un univers cohérent, et pas de plans muets. L'image passe après les blagues. L'auteur garde la formule (une mini-série sur l'actualité) et les inserts : ces vidéos servent de notes
  d'écriture, rassemblées dans [NOTES_ECRITURE.md](NOTES_ECRITURE.md), avec les tendances du moment
  (relevé des chaînes de parodie faites à l'IA : les vidéos de 12 à 30 s font jusqu'à 3,2 millions de vues) et
  plusieurs éléments cultes par personnage, à faire tourner d'un épisode à l'autre.
- **Les lèvres sans LatentSync en 1080p ?** En 1080p, LTX anime déjà les lèvres sur la voix imposée, avec une
  bouche plus nette. Mesure brute sur un gros plan (corrélation entre l'ouverture de la bouche et le volume de
  la voix) : 0,24 pour LTX seul en 720p, 0,30 en 720p avec LatentSync (la version actuelle), 0,39 pour LTX seul
  en 1080p, 0,46 en 1080p avec LatentSync. À confirmer sur un plan de Léna et un plan à deux personnages.

### Des agents qui se relisent (11 déc., fin d'après-midi)

- **1080p, pourquoi pire avec la LoRA ?** La LoRA de Léna a été entraînée sur des clips en 512 px, sans le son.
  En 720p, LTX travaille en 352×640 au premier passage, proche de l'entraînement ; en 1080p, c'est 544×960, hors
  de ce qu'elle connaît. Et ne connaissant pas le lien entre la voix et la bouche, elle l'affaiblit : en 1080p,
  Léna sourit lèvres closes pendant qu'elle parle (score 0,26), alors que Marine, sans LoRA, articule bien
  (0,39). Un seul essai par cas, donc à confirmer. Décision de l'auteur : on reste en 720p (le 1080p est 5 à 7
  fois plus long).
- **Lèvres hybrides** : sur un plan à un seul personnage, le script mesure si la bouche suit la voix, avec la
  bouche de LTX et avec celle de LatentSync, et garde celle de LTX (plus nette) sauf si LatentSync fait
  nettement mieux.
- **Un agent vérifie chaque plan** (étape « vérification » de la fabrication) comme l'auteur le regarde :
  - les lèvres suivent-elles la voix ?
  - la prise dit-elle le texte (Whisper : « Gléna », un « Et » ajouté) ?
  - le visage est-il resté le même que sur l'image de départ ?
  - Gemma regarde trois images du plan : voitures, vêtements modernes, visages ou mains déformés, personnage en
    trop.

  Un plan raté est refait, avec une autre prise de voix si c'est la voix qui pèche, sinon avec un autre tirage,
  et seule la meilleure version est gardée. Rapport dans `verification.md`.
- **Le scénario perdait son sens au découpage** : dans l'épisode 5, « La Cour de cassation me cale ça le 4 mars »
  était devenu « Tout est calé le 4 mars », et « pour diriger la France, on n'a pas besoin d'être exemplaire »
  avait disparu. Pour tenir 12 mots par réplique, le metteur en scène coupait des idées et ajoutait du
  remplissage (« C'est n'importe quoi ! » deux fois). Un contrôle relève maintenant les répliques du
  pseudo-scénario dont les mots importants ont disparu, et demande une fois au metteur en scène de les couper en
  répliques courtes plutôt que de les vider. Sur l'épisode 5, il relève exactement les quatre pertes.
- **Éléments cultes** : chaque fiche de personnage a les siens, et le scénariste de l'actualité pioche ceux qui
  collent à l'épisode. Essai sur l'actualité du jour : Mélenchon harangue avec « le bruit et la fureur » et
  « ma personne est sacrée », Bardella demande « mais est-ce que c'est chiffré ? », Marine part de son grand rire
  grave ; les sujets interdits ont été respectés.

### Le grand rangement (11 déc., soir)

L'auteur ne s'y retrouvait plus : « on approche du plat de spaghetti ». Deux symptômes, le même jour :

- La règle « ouvrir sur Léna » était écrite à **trois endroits**, et il a fallu la corriger trois fois.
- Chaque épisode se fabriquait avec **des scripts copiés-collés** dans son dossier, hors de l'application.

Ce qui a changé :

- **Une seule bible de la série** (`serie.yaml`, page « Série » de l'app) : univers, satire, langue, ouverture, fin.
  Tous les agents la lisent, y compris celui du découpage, qui ne recevait pas jusqu'ici la description de la
  série.
- **Une seule commande de fabrication**, aussi lancée par un bouton de l'app : images → voix → clips → vérification
  → film, avec les réglages validés. La page montre l'étape en cours et le journal ; on peut l'arrêter.
- **Les voix de référence et le LoRA vidéo sont sur la fiche du personnage**, et non plus éparpillés dans les dossiers
  d'épisodes. Depuis l'app, on peut écouter un extrait, en ajouter un ou inventer une voix (Qwen3-TTS
  VoiceDesign) pour un personnage sans enregistrement réel.
- **Les épisodes sont numérotés** dans la liste des projets (« Épisode 6 · Le Bug de Gaspard »).
- **Le scénario se réécrit depuis le projet** : bouton « Réécrire avec l'agent d'actualité ».
- La carte de l'ensemble est dans [ARCHITECTURE.md](ARCHITECTURE.md).

Deux règles nouvelles, venues de l'auteur :

- **Ouvrir sur un politique, jamais sur Léna** : le public ne la connaît pas encore, il reconnaît les politiques. Il
  faut garder 50 % des spectateurs à 3 secondes. Les 3 accroches proposées pour « Le Bug de Gaspard » ouvrent
  toutes sur Mélenchon, et un contrôle refuse une accroche sans personnalité réelle.
- **Les petits défauts font commenter** : une main ratée ou des menottes qui disparaissent ne justifient plus de
  refaire un plan. Le vérificateur ne relance que pour les lèvres, la voix, un personnage absent ou un visage qui
  change. Seuils recalés sur son avis : lèvres à 0,18 jugées bonnes, à 0,09 trop molles.

Une erreur aussi :

- Pour « Le Bug de Gaspard », l'agent avait écrit une bonne version, et je l'ai réécrite à ma façon. L'auteur
  préférait celle de l'agent. Désormais, un désaccord sur un scénario se signale ; on ne le réécrit pas.
- Une phrase du 1er jet (« les banquiers cachent l'or… c'est un complot ») reprenait un vrai cliché antisémite, dans
  un épisode qui parle justement de partages antisémites. La bible interdit maintenant ce genre de cliché, même
  dans la bouche d'un personnage ridicule.

### Vraies voix, nouveau personnage, prompts qui suivent l'auteur (11 déc., nuit)

**Une vraie voix par politique.** Comme pour Marine Le Pen, chaque politique est cloné à partir d'un vrai extrait.
La méthode :

1. Deux vidéos publiques par personne, les 4 premières minutes.
2. Voix isolée par Demucs, puis découpée en phrases par Whisper.
3. Fenêtres de 9 à 15 s, sans question (une question, c'est souvent le journaliste).
4. Le bon extrait est celui qui ressemble le plus à la voix de **son autre vidéo** (empreinte vocale
   Resemblyzer) : les journalistes changent d'une vidéo à l'autre, le politique non.

Résultat :

- 6 voix, avec une ressemblance de 0,88 à 0,94 entre les deux vidéos de chaque politique : Mélenchon (posée,
  plus une colère pour ses « FACHO ! »), Bardella (remplace un extrait d'origine inconnue), Lecornu, Attal,
  Retailleau et Glucksmann.
- Chaque source est notée dans `output/voix/references/<personnage>/SOURCE.md`.
- Deux pièges, à éviter en relisant le texte : un extrait d'Attal contenait une relance du journaliste, et deux
  versions de Whisper n'entendaient pas la même fin de phrase pour Glucksmann.
- **Gaspard** est un personnage inventé, donc sans vrai enregistrement. Sa voix est inventée à partir de sa
  description (Qwen3-TTS VoiceDesign). Vérification : elle est plus proche de Macron que de Léna, c'est bien une
  voix d'homme qui crie.

**Sébastien Lecornu**, nouveau personnage :

- 14 photos libres de droits (Wikimedia Commons) : de face, de profil et de trois quarts, des deux côtés. Les
  licences sont dans `SOURCES.md`.
- Premier essai raté (une caricature de dessin animé) : la consigne des fiches demandait toujours une
  caricature, même pour le style réaliste. C'est corrigé : un style « prise de vue réelle » demande le même vrai
  visage, en photo.
- Pas de LoRA pour lui : Marine Le Pen rendait mieux sans.

**Quand l'auteur change une scène, les prompts suivent.** L'auteur avait modifié des répliques directement dans
les scènes. Avant ce soir :

- les répliques allaient déjà dans le prompt vidéo, et la voix était refaite ;
- mais « ce qui se passe » ne changeait ni le prompt d'image ni celui d'animation, et une image déjà dessinée
  n'était jamais refaite.

Désormais :

1. Une scène dont « ce qui se passe » ou une réplique a changé est marquée « prompts » dans la liste.
2. Le metteur en scène réécrit ses prompts en changeant le moins possible : on garde la version d'avant pour lui
   montrer ce qui a changé.
3. Si le prompt de l'image change, l'image est redessinée. L'ancienne reste dans les versions.
4. Le mouvement est ensuite réadapté à la nouvelle image avant l'animation.
5. La fabrication le fait d'elle-même avant de dessiner.

Dans l'app, deux boutons : « Mettre à jour les prompts des scènes modifiées » et « Tout revérifier », qui relit
toutes les scènes d'un coup au lieu de demander l'avis du metteur en scène scène par scène.

**Trois corrections après le retour de l'auteur (même soir) :**

- **Un personnage inventé sans image de référence change à chaque plan.** Gaspard avait été créé par l'agent
  d'actualité avec une description, mais sans image. Chaque scène dessinait donc un Gaspard différent. Le premier
  dessiné (scène 4) devient son modèle : il est ajouté à sa fiche, et son portrait et sa fiche complète sont
  générés à partir de lui. Sa tenue écrite (redingote rouge, panneau-sandwich) ne correspondait pas à cette image :
  elle a été réécrite pour suivre l'image. Ses autres scènes ont été redessinées et il est maintenant le même
  partout. À retenir : un personnage créé par l'agent doit recevoir une image avant toute fabrication.
- **Regarder n'est pas changer.** Choisir « Arcane » dans la page Personnages pour voir les personnages faisait
  passer toute la bibliothèque dans ce style, et donc les nouveaux épisodes aussi. Ce menu ne fait plus qu'afficher.
  Le style de la série se change dans la page Série, avec un bouton et une confirmation.
- **Essayer une voix** : dans la fiche, on tape une phrase, on choisit le ton, et la voix clonée la dit, comme dans
  un épisode. Les 12 derniers essais restent à réécouter.

### Une file d'attente pour la carte, et le passage à Arcane (11 déc., soir)

**La file d'attente de la carte graphique.** Avant, une commande lancée pendant qu'un épisode se fabriquait était
refusée (« la carte est prise, réessaie »). Maintenant chaque génération (agent, image, vidéo, voix, montage) prend
un ticket et attend son tour. Un panneau rétractable, sur le bord droit de l'app, montre ce qui tourne et ce qui
attend. La croix retire une génération en attente. La file passe d'un processus à l'autre : la fabrication d'un
épisode, l'app et les scripts d'entraînement y font la queue ensemble. Un épisode en cours laisse donc passer une
image entre deux clips, sans s'arrêter.

**Un bug trouvé en relançant l'épisode 6 :** l'étape « clips » n'animait plus rien. Elle redessinait seulement les
images en attente : un `elif` avait été fusionné avec la condition des images. Le journal de fabrication
montrait « clips » puis « vérifier » à la même seconde, et c'est ce qui a mis sur la piste.

**Les services survivent à la session.** L'app, ComfyUI et la fabrication tournaient dans le même groupe de
processus que la session de l'assistant. Quand la session a redémarré, ils ont tous été arrêtés. Ils sont
maintenant lancés comme services utilisateur (`systemd-run --user`).

**Voix d'Attal et de Glucksmann.** Cinq vidéos chacun, la voix isolée de la musique et des journalistes (Demucs),
puis découpée en phrases (Whisper). Pour chaque fenêtre de 9 à 15 s, on mesure si elle ressemble aux fenêtres des
*autres* vidéos : le journaliste change d'une vidéo à l'autre, l'homme politique non. Les deux meilleurs extraits
de chacun, coupés sur une fin de phrase, deviennent des **voix candidates**. Elles disent la même phrase que la voix
actuelle, et rien ne change tant que l'auteur n'a pas cliqué sur « Garder cette voix ». L'app sait maintenant le
faire avec n'importe quel enregistrement : « Proposer à l'écoute ».

**LoRA de style Arcane.** Jeu de données : les 17 clips de l'épisode 1 et les scènes 1, 4 et 13 de l'épisode 2.
Les scènes 7 à 9 de l'épisode 2 sont écartées, car elles sont hors du style. Un clip de l'épisode 1 est aussi
écarté : il porte un sous-titre incrusté (« On est en France! »), que la LoRA aurait appris. Cela donne 38
segments de 81 images. Les légendes décrivent seulement ce qu'on voit (cadrage, personnes, gestes, lieu,
lumière), jamais la technique de dessin. Elles finissent toutes par la phrase de style que l'app envoie déjà à
LTX pour Arcane : la LoRA répond donc aux prompts que l'app écrit de toute façon. La LoRA appartient au style
(`styles.yaml`). L'app ne l'affiche pas et la garde quand elle enregistre les styles. La LoRA de Léna, entraînée
sur des vidéos réalistes, ne s'applique plus qu'aux styles réalistes : sur un visage peint, elle ramènerait le
visage photographié.

**Le plateau Arcane.** Un axe de caméra (face au four, vers la porte, derrière le comptoir) peut maintenant être
redessiné dans un autre style depuis la page Lieux. C'est la même pièce et le même cadrage, avec les planches du
style pour le rendu.

**Les lèvres dans un style peint.** Dans l'épisode 7, LatentSync redessine la bouche en basse résolution, et ça
se voit sur un visage peint (scène 2). Dans un style peint, on garde désormais les lèvres de LTX, sauf si celles
de LatentSync sont nettement meilleures : il faut 0,15 d'écart au score de synchronisation, contre 0,02 en
réaliste.

**Le jeu muet ne passe pas.** En regardant l'épisode 6, l'auteur a vu que la communication non verbale ne se
lit pas. Le sursaut de Mélenchon (scène 6) est trop timide pour être drôle. Le regard sceptique de Léna
(scène 13) ne montre rien. Il y avait deux causes :
- le metteur en scène avait pour consigne de retirer « les gestes brusques », d'où un « jumping slightly » ;
- le prompt décrivait un état intérieur, « eyes sparkling with irony », que la vidéo ne sait pas montrer.

Ce qui change, dans les règles du mode (modifiables dans l'app) et dans les deux agents de mise en scène :
- le dialogue porte ce qu'il faut comprendre ;
- un plan muet décrit l'expression muscle par muscle et en grand (« she raises one eyebrow high and looks
  sideways at him, lips pursed ») ;
- une réaction comique est énorme mais sur place : les épaules, la tête, les yeux et la bouche jouent, sans saut
  ni course.

**Le téléphone de la scène 9.** Dans l'épisode 6, le découpage écrit « as if holding a smartphone » pour un
geste de swipe dans le vide. FLUX a dessiné un vrai téléphone. Le metteur en scène qui adapte le mouvement à
l'image a suivi l'image (« swipe sur l'écran du téléphone ») au lieu de signaler l'anachronisme. On a laissé le
vérificateur juger, pour voir s'il le relèverait. Il ne l'a pas vu : il a noté « main légèrement déformée » et
jugé le plan bon. Sa consigne excusait le téléphone du selfie de Léna et ne comptait comme grave que les
voitures, les rues et les vêtements.

L'erreur est maintenant arrêtée à trois endroits :
- **à l'écriture :** un prompt d'image qui nomme un objet d'aujourd'hui (smartphone, écran tactile,
  ordinateur...) est renvoyé à l'agent, sauf pour un selfie ;
- **à l'adaptation à l'image :** un tel objet dessiné par erreur est signalé comme une image ratée, et le jeu
  ne se bâtit pas dessus ;
- **à la vérification :** hors selfie prévu, c'est un anachronisme, et le plan est à refaire.

**La nuit du 11 au 12 décembre.** L'épisode 6 est fini (37,9 s).

L'entraînement de la LoRA de style Arcane, lui, a été arrêté au bout d'une minute et demie. Le garde-fou de
mémoire l'a tué : en chargeant le modèle vidéo, la mémoire vive libre est tombée à 328 Mo, et la swap était
déjà pleine. L'épisode 7 est donc parti sans la LoRA, comme prévu dans ce cas. Ses clips ont été faits
jusqu'à la scène 24.

**Des plans trop difficiles pour le moment (épisode 7).** En regardant l'épisode 7, l'auteur a relevé trois
défauts :
- **Mélenchon dédoublé (scènes 11 et 12).** Le prompt d'image disait « turning toward Lecornu », alors que
  Lecornu n'était pas dans la scène. Le modèle d'image a dessiné un second personnage, et c'était un
  deuxième Mélenchon. L'agent qui adapte le mouvement à l'image lui a même donné un rôle (« l'homme derrière
  lui serre la trompette »). La scène 12 démarre sur la dernière image de la 11 et hérite du double.
- **La trompette seule (scène 7).** C'est un insert en très gros plan, sans repère : on ne sait ni à qui elle
  est, ni ce qu'elle raconte.
- **Le faux Lecornu (scène 20).** Lecornu sort de dos. LTX le fait se retourner et invente un visage.

Le metteur en scène connaît maintenant les plans que le modèle vidéo ne sait pas encore faire. Le
découpage et le metteur en scène renvoient :
- un prompt d'image qui nomme un personnage absent de la scène (il faut écrire « looking off-screen to the
  left ») ;
- un personnage de dos (une sortie se filme de face ou de trois quarts) ;
- un insert en très gros plan.

Les inserts deviennent rares : un ou deux par film, au lieu d'un plan sur quatre. Ils sont réservés à un
objet qui se comprend seul, cadré avec la main et la manche du costume.

L'agent qui regarde l'image dessinée signale un personnage dessiné deux fois au lieu de le faire jouer. Le
vérificateur compte ce double comme une raison de refaire le plan.

**Des visages effrayants (épisode 7, scènes 17 et 24).** La règle « réaction énorme » écrite la veille est
allée trop loin. Le prompt de la scène 17 demandait « eyes widening further to the maximum ». Il s'agissait de
trois clients, c'est-à-dire de figurants sans image de référence, dont le modèle invente le visage : on a eu des
yeux exorbités et des bouches béantes. La règle devient :
- une réaction est franche mais humaine : jamais de grimace, d'yeux exorbités ni de bouche béante ;
- Léna garde toujours un beau visage ;
- des figurants en gros plan sont renvoyés à l'écriture : la réaction passe par un personnage du casting.

Dans la scène 24, Léna part de la dernière image de la 23. Son visage y avait dérivé : 0,89 de ressemblance
sur l'image dessinée, contre 0,70 à la fin du clip. Le vérificateur ne signale rien au-dessus de 0,45. Un plan
enchaîné repart désormais de l'image dessinée du plan précédent (son image de fin s'il en a une) quand un
visage a perdu plus de 0,10 de ressemblance. Le découpage ne coupe plus une réplique en deux gros plans
enchaînés : chaque moitié a sa propre image.

**La LoRA de style Arcane, enfin entraînée (nuit du 13 au 14 décembre).** Les deux premiers essais ont été
tués faute de mémoire vive, au même endroit : avant de mettre en cache les vidéos du jeu de données, ai-toolkit
déplace le transformeur de 14 Go de la carte graphique vers la mémoire vive. Sur une machine de 30 Go, ça ne
passe pas.

Un petit lanceur, `~/ai-toolkit/run_nomove.py`, laisse les modèles sur la carte pendant cette étape, où seul le
VAE travaille. La mise en cache est alors passée en 38 secondes, sans descendre sous 4,4 Go de mémoire libre.
L'entraînement a ensuite fait ses 2 000 pas en 3 h 53, à 6,9 s par pas.

Pour juger la LoRA sans toucher à l'app, un script a refait 16 plans de l'épisode 7 deux fois, sans puis avec la
LoRA (force 0,8). Les deux versions partent de la même image, du même prompt, de la même voix et de la même
graine, sans retouche des lèvres. Les deux versions sont montées côte à côte dans
`output/comparaisons/lora_arcane/`. Premières impressions :
- sur Léna, les deux versions sont proches ; la LoRA donne une texture un peu plus peinte ;
- sur Lecornu, la LoRA change surtout le cadrage et le jeu : la scène 19 garde le plan bras croisés au lieu de
  zoomer sur un visage plus photographique.

La LoRA n'est pas encore dans `styles.yaml` : l'auteur décide après avoir regardé.

Relancé sur les scènes 7, 11 et 20, le metteur en scène a proposé :
- la trompette en gros plan dans une main à manche 1789, contre le comptoir ;
- Mélenchon seul, le regard hors champ ;
- Lecornu de trois quarts, qui marche vers la porte ouverte.

### Un épisode d'actualité de bout en bout, personnage réel compris (15 déc., soir)

Après le redémarrage de la tour, l'auteur avait peu de temps : lancer l'app, chercher l'actu, valider une idée,
et laisser l'épisode se faire dans la nuit. Il a choisi « Le Match Parfait » : David Lisnard, Grand prix de
l'humour politique pour « Ne perdez plus de temps à essayer de me convaincre ; je vais voter pour moi ».

**Créer un personnage réel en autonomie, avec des sources libres.**
- **Photos** : deux portraits de 2026 sur Wikimedia Commons, sous licences CC BY-SA 4.0 et CC BY 4.0, crédits notés.
  Ils deviennent des images « source » de la fiche, puis l'app dessine un portrait et une fiche complète dans le
  style de la série. Le visage est ressemblant du premier coup.
- **Voix, quatre tons** : posé (franceinfo), provocateur et combatif (débat face à Zemmour), amusé (entretien du
  Figaro). Pour chaque interview, Whisper découpe en phrases. L'empreinte vocale (Resemblyzer), comparée à un
  passage où c'est forcément lui qui parle, écarte le journaliste. Chaque extrait est vérifié par moitié, isolé
  par Demucs et normalisé.
  - Un passage ironique de RTL a été rejeté : le journaliste finissait la phrase.
  - La description générée par l'agent le vieillissait (« mid-60s » alors qu'il a 57 ans) : corrigée d'après
    les photos.

**La cliente, de l'Arcane au réaliste.** Son seul dessin était en style Arcane. Le portrait redessiné à partir
de ce dessin est sorti photoréaliste, mais la fiche complète gardait un air de dessin sur les quatre faces.
Solution : retirer l'image Arcane et repartir du portrait réaliste. Sa description lui figeait aussi une
expression affolée (« yeux grands ouverts, bouche entrouverte »), ce qui explique les visages effrayants de
l'épisode 7. Elle a été remplacée par un visage neutre et vivant. Sa voix a été inventée par Qwen3-TTS
d'après une description.

**L'auteur oriente l'agent sans réécrire à sa place.** L'auteur voulait relier Lisnard à Macron : « Macron bis »,
candidat des JT, ascension rapide, programme proche de celui de 2017, et le tic « for sure ».
- La réécriture du scénario depuis le projet prend désormais des **consignes de l'auteur** : un champ sous le
  bouton, prioritaire sur l'angle de l'idée.
- L'agent lit maintenant la personnalité **entière** des personnages de l'idée (elle était coupée à 220 caractères).
- Deux réécritures :
  - la première a gardé le « swipe » d'application de rencontre ;
  - l'auteur l'a refusé : l'anachronisme amuse, mais le modèle vidéo ne le comprend pas, il faut rester terre à
    terre. La seconde passe par des tracts, avec un sceau « Approuvé par Jupiter » à l'effigie de Macron et
    « rupture stable, en même temps… for sure ! ».

**Plus de carton « Boulangerie de Léna, 1789 ».** L'auteur le trouvait lourd en ouverture de chaque épisode. La
règle du mode et les deux consignes du découpage l'interdisent maintenant : le décor et les costumes situent
la scène, un carton ne sert plus qu'à une ellipse drôle.

**Un scénario retouché perdu deux fois, et un verrou pour que ça n'arrive plus.**
- **Le défaut** : une étape d'histoire (analyse, bible, accroches) lisait le projet, attendait le modèle de
  langage plusieurs minutes, puis réenregistrait le projet entier. Une première passe, lancée sur l'ancien
  scénario, a ainsi remis le « swipe » après la réécriture. Puis ma remise en place a écrasé la dernière
  réplique retouchée par l'auteur.
- **Le correctif** :
  - chaque étape n'écrit plus que son propre résultat, sur une copie relue juste avant ;
  - tant qu'un agent travaille, le projet est verrouillé : la page affiche le scénario en lecture seule avec le
    nom de l'étape, le serveur refuse toute modification du scénario et tout second lancement ;
  - « refaire l'histoire » tient le verrou d'un bout à l'autre.

**Deux autres trous comblés dans la nuit.**
- **Un personnage inventé sans aucune image** (le chroniqueur, Karim) a maintenant son portrait dessiné d'après
  sa seule description. Ce portrait sert ensuite de référence aux autres vues.
- **Deux voix inventées étaient tombées en panne de mémoire.** La carte était libérée au moment de la demande,
  mais la voix attendait son tour derrière un découpage qui rechargeait le modèle de langage (22 Go). La carte
  est désormais libérée quand la voix démarre vraiment.

**Deuxième épisode de la nuit : « Le Marché de Noël ».** L'idée vient de l'auteur. Elle part de la polémique
sur l'aligot et la tartiflette halal au marché de Noël des Champs-Élysées (reportage de CNews), et des
banquets du Canon français, que des élus voudraient interdire. Le déroulé a été construit à deux :
- un chroniqueur télé inventé s'indigne d'une tartiflette halal ;
- Karim, un client fidèle, veut juste partager Noël, et on ne se moque jamais de lui ;
- Léna rappelle que le Noël du chroniqueur sort surtout des magasins ;
- le banquet « tout le monde est invité » ne propose que du cochon et du vin.

La cible est le double discours, pas une religion. Cette limite a été posée et acceptée avant l'écriture. Le
texte est celui de l'auteur, mis au format du pseudo-scénario ; l'app fait le reste.

**Le chroniqueur devient Louise Montangon.** L'auteur a voulu une vraie chroniqueuse de CNews, Louise
Montangon, en jeune princesse du royaume, noble et hautaine. Elle est faite comme Lisnard :
- quatre images tirées d'un entretien du Figaro donnent le visage ; robe de princesse, diadème, et ses
  lunettes ;
- quatre tons de voix (posé, indigné, hautain, amusé) pris dans quatre vidéos différentes, la voix isolée
  de la musique ; chaque extrait porte ses mots exacts et l'émotion qu'il sert ;
- sa fiche cite ses vraies phrases (« Le halal n'a rien à faire sur un marché de Noël »).

**L'accroche devient facultative.** L'auteur écrit déjà son ouverture dans le scénario. Proposer d'autres
accroches faisait doublon, et il fallait en choisir une pour pouvoir découper les scènes. Par défaut, la
scène 1 est maintenant l'ouverture du scénario, mot pour mot. Une variante choisie peut aussi être retirée.

**Les répliques de l'auteur restent mot pour mot.** Au premier découpage du « Candidat Miroir », le modèle a
raccourci des répliques pour les faire tenir dans des plans de 3 secondes. Il a perdu « le seul candidat »,
« par son camp » et « Dis-moi David ». La vérification portait sur le sens de tout l'épisode, et le sens
restait à peu près juste. Elle vérifie désormais chaque mot de trois lettres ou plus, dans l'ordre. Une
réplique trop longue pour un plan se coupe en deux plans au lieu d'être abrégée. Au second découpage, il ne
manquait plus aucun mot.

### Finir deux épisodes d'actualité : voix, lèvres, montage (16 déc.)

« Le Candidat Miroir » (épisode 8, David Lisnard) est terminé, et « Le Marché de Noël » (épisode 9, Louise
Montangon) est en fabrication. La journée a surtout corrigé ce que l'auteur a vu et entendu en regardant les
films.

**Une prononciation à part du texte.** Lisnard dit « For sure » comme Macron, mais le clone lisait « force ».
Une réplique peut maintenant avoir sa prononciation (« Fore shour ! »). La voix dit la prononciation, les
sous-titres gardent le texte, et le vérificateur accepte l'une ou l'autre.

**Refaire une scène donne une nouvelle prise.** Une scène refaite repartait de la même graine et redonnait
presque le même clip. La graine change maintenant à chaque version.

**Une voix qui change fait redire les répliques.** La voix de La Cliente a été remplacée (l'auteur la
trouvait insupportable). Avant, l'app ne comparait que les mots et le personnage, et elle gardait les
anciennes prises. Chaque réplique retient maintenant l'extrait de voix qui l'a dite.

**Ajouter ou retirer une scène déplace ses fichiers.** Retirer trois scènes du « Marché de Noël » décalait
la numérotation des prises, des répliques et des minutages. Les clips déjà faits auraient pris la voix et
les sous-titres d'une autre scène. Tout suit maintenant la scène.

**La prise gardée est celle qui ressemble le plus au personnage.** Parmi les prises qui disent bien la
réplique, l'app choisit celle dont la voix est la plus proche de l'extrait de référence (Resemblyzer). La
scène 7 de Louise Montangon avait gardé la prise la moins ressemblante (0,67 contre 0,83).

**Des lèvres qui bougent assez.** Un personnage dessiné la bouche fermée sur un sourire la garde fermée dans
la vidéo. Les plans parlants partent maintenant d'une image prise en pleine phrase, la bouche entrouverte. Le
vérificateur refait un clip sous 0,30 de synchronisation (au lieu de 0,12) : 0,27 paraissait encore mou à
côté de 0,39 à 0,49.

**Le gag du masque.** « Lisnard enlève son visage, c'est Macron » ne marchait pas en un plan : la vidéo ne
sait pas faire tomber un visage. Il est devenu deux plans : Lisnard tire sur la peau de son visage, puis
Macron tient le masque. L'auteur a ensuite montré une vignette de presse où le masque est à moitié soulevé :
c'est cette composition qui a été redessinée. Dessous, Macron devait porter le costume de Lisnard, mais
l'image copiait celui de sa fiche. Une scène peut maintenant donner à un personnage un autre costume, le
temps d'un plan (un déguisement).

**Le son était en retard sur les lèvres.** En mesurant le film, le son de chaque plan arrivait un peu plus
tard que son image : 0,02 s au début, 0,25 s à la fin des 46 s. L'œil voit le décalage à partir d'environ
0,12 s, ce qui expliquait une partie des lèvres « qui ne suivent pas ». La cause : l'assemblage posait chaque
plan à la fin de son flux le plus long, et chaque son AAC ajoutait son délai d'encodage. L'image et le son
sont maintenant assemblés séparément, chaque plan à son nombre exact d'images. Tous les plans parlés sont à
0 ms.

**Le « tseu » de Lisnard.** Lisnard émettait un petit bruit avant chaque réplique. Deux de ses extraits de
référence commençaient par un son absent de leur texte : un « et », puis un bout de mot coupé. Le clone
apprenait que c'était sa façon de commencer, comme le « Et » de Marine Le Pen. Les extraits sont recoupés sur
leur premier mot. Le montage coupe aussi le son avant le premier mot de chaque réplique, en gardant de la
place pour la première consonne. Il repère la prise dans le clip par son son : elle y est 50 ms plus tôt que
prévu, et la première coupe tombait à côté. Whisper entend toujours chaque mot.

**Un plan entier au montage.** Le montage coupe chaque plan sur ses mots, et un plan muet sur 1,8 s. Le clin
d'œil de Macron tombait après. Une case « Plan entier au montage » garde tout le clip.

**Pas de plan muet au début.** L'auteur a coupé la scène 2 du « Marché de Noël » : un plan sans réplique dans
les dix premières secondes perd le spectateur. C'est maintenant une règle du mode : un plan muet n'existe que
s'il montre un gag.

**Un son d'épisode d'un seul tenant (essai).** L'auteur aimerait que le son coule d'un plan à l'autre, sans
répliques hachées. Premier banc d'essai :
- les voix propres sont reposées sur le film, mises au même niveau une seule fois, avec ou sans une ambiance
  continue de boulangerie (MMAudio) ;
- des musiques ACE-Step 1.5 ont aussi été essayées, mais l'auteur ajoute lui-même le fond sonore sur
  TikTok.

La suite, plus tard : générer un long son des dialogues d'abord, puis couper le film dessus.

**Une voix moins « IA » pour La Cliente.** Trois voix de dames âgées décrites à Qwen (VoiceDesign) et trois
vraies voix de Common Voice (CC0) attendent parmi les essais de la fiche, pour les prochains plans.

### Pourquoi tant de reprises, et le mode musique (16 déc., soir)

**Le bilan du « Candidat Miroir ».** 52 vidéos pour 26 plans, soit 26 reprises, environ trois heures de carte
graphique. Par cause :

| Cause | Reprises | Qui l'a vue | Réponse |
|---|---|---|---|
| Lèvres qui ne bougent pas assez | ~8 | surtout l'auteur | vérificateur à 0,30, images bouche entrouverte, son recalé sur l'image |
| Voix de La Cliente refusée après coup | 7 | l'auteur | à faire : écouter une nouvelle voix avant les clips |
| Gag du masque (transformation) | 7 | l'auteur et le vérificateur | règle du mode : une transformation = deux plans ; costume par plan |
| « For sure » lu « force » | 1 (+ une main) | le vérificateur | prononciation, puis réécriture automatique |
| Image (anachronisme, visage qui change) | ~4 | le vérificateur | le vérificateur fait son travail seul |

Deux causes étaient cachées :
- Le décalage du son au montage (jusqu'à 0,25 s en fin de film) faisait paraître désynchronisés les plans de
  la fin. Le plan de la 35e seconde a été repris deux fois pour cela.
- Un modèle de langage chargé sur le processeur au lieu de la carte rendait chaque appel d'agent très lent.

**Ce qui rend le système plus autonome :**
- Une réplique qu'aucune prise ne dit (Whisper entend « force ») reçoit une écriture phonétique proposée par
  l'agent local. Elle est redite et gardée seulement si elle est mieux entendue. Avant, c'était « à refaire
  à la main ».
- Un plan enchaîné (il part de la dernière image du plan d'avant) qui se retrouve derrière le plan d'un autre
  personnage, après une suppression, retrouve sa propre image. L'agent écrit son prompt. Dans « Le Marché de
  Noël », Léna disait l'annonce de Louise.
- Avant chaque appel d'agent, le modèle de langage resté sur le processeur est rechargé sur la carte. On le
  repère avec nvidia-smi, car Ollama annonçait 1 à 2 Go pour un modèle de 20 Go.

**Le mode musique.** L'idée de l'auteur : chanter l'épisode sur un morceau rock / métal, puis animer sur la
musique. Les répliques ne seraient plus hachées, et un vrai rythme visuel deviendrait possible. Première
brique :
- **Les morceaux de référence** sont rangés dans la bibliothèque, à commencer par « La Puissance du Pouvoir »
  d'Ultra Vomit. Une analyse donne le tempo (129 BPM), les sections et la part chantée (deux tiers). Seul le
  style est repris : jamais les paroles, la mélodie ou la voix. L'enregistrement reste sur la tour.
- **Le parolier (agent local)** transforme le scénario en chanson :
  - chaque réplique est chantée mot pour mot et dans l'ordre (contrôlé mot à mot) ;
  - le refrain reprend une réplique forte ;
  - chaque passage instrumental montre un gag du scénario, jamais un plan vide.
- **ACE-Step 1.5** compose et chante la chanson sur la tour, en une minute environ.

### Écouter avant de tourner, choisir sa chanson, finir en boucle (16 déc., nuit)

**Une voix s'écoute avant les clips.** Les 7 reprises de La Cliente venaient d'une voix refusée une fois les
vidéos faites. Désormais, une production s'arrête avant les clips tant qu'un personnage qui parle a une voix
que personne n'a écoutée. Sur la page Personnages, l'auteur l'écoute puis clique « Voix écoutée » ou « Garder
cette voix ». Une minute d'écoute évite une heure de vidéos.

**La chanson se choisit dans l'application.** Le panneau « Musique » du projet fait tout :
- l'auteur choisit le morceau de référence ;
- le parolier écrit la chanson ;
- ACE-Step en compose plusieurs versions, dans un processus à part qui attend son tour sur la carte ;
- l'auteur écoute et garde la sienne.

Chaque version reçoit une note « paroles comprises » : Whisper la réécoute et compte les répliques qu'il
retrouve. Une version où le chanteur bredouille se repère sans tout écouter.

**Nouvelle règle d'écriture : l'épisode tourne en boucle.** L'auteur a remarqué que la conclusion de fin fait
partir le public. Quand on conclut, le spectateur sait que c'est fini. L'épisode 1, qui revenait sur sa
première scène, gardait mieux son audience. Sur TikTok, une vidéo qui recommence sans coupure se regarde deux
fois. La règle de la série devient :
- la fin ne conclut pas, elle relance le début ;
- la dernière scène revient sur le politique de l'ouverture, au même endroit, dans le même cadre ;
- la dernière réplique appelle la première, et la réplique d'ouverture lui répond ;
- Léna place sa pique avant, sans morale, sans selfie d'au revoir.

Elle est aussi technique. Le dernier plan reçoit comme image de fin l'image de départ du premier plan : le
modèle vidéo y atterrit. Au montage, le premier plan garde sa première image et le dernier sa dernière. Les
nouveaux épisodes bouclent par défaut, avec une case à cocher dans les réglages du projet. Les anciens
épisodes ne changent pas.

Au passage, l'enregistrement de la bible de la série depuis l'application effaçait les commentaires du
fichier et en cassait la mise en page. Elle l'écrit maintenant comme on l'écrit à la main.

**Une règle écrite ne suffit pas, il faut la vérifier.** Avec la nouvelle règle dans la bible, l'agent
d'actualité a bien ramené Marine au comptoir « exactement comme au début ». Puis il a ajouté un dernier plan
de Léna, avec un clin d'œil et « Allez, on recommence ? ». Il a aussi glissé « une manœuvre des
mondialistes », un cliché complotiste que la bible interdit. Sa relecture automatique vérifie maintenant
trois choses :
- le dernier moment montre le politique du premier ;
- il ne dit pas au revoir (clin d'œil, selfie, face caméra) ;
- aucun cliché complotiste connu n'apparaît.

Quand un point manque, l'agent reprend son texte.

**La voix doit arriver tout de suite.** L'auteur a écouté les trois premières versions de la chanson. Il
aime l'intro de la 1 et celle de la 3, et le pré-refrain de la 2. Mais les paroles doivent arriver dans les
2 à 3 premières secondes. La mesure l'explique : le parolier prévoyait 3,7 s d'intro, et ACE-Step en
ajoutait de lui-même. La première parole tombait à 8, 15 et 18 s. Le chant prenait du retard et la fin
n'était jamais chantée. Désormais :
- ACE-Step reçoit 12 s de plus ;
- Whisper repère le premier et le dernier mot chanté ;
- la version est coupée une mesure avant le premier mot, et après le dernier, une fois passées les sections
  instrumentales prévues.

On garde ainsi la fin de l'intro, celle qui lance la voix. Le panneau affiche « voix à x s ».

Deux limites restent :
- **une seule voix pour tous les personnages** : ACE-Step chante tout avec la même ;
- **un léger grésillement** sur certaines versions : ce n'est pas de l'écrêtage, le pic reste sous 0 dB.
  C'est le modèle « turbo » en 8 étapes.

### Choisir ses prises, retrouver un plan perdu, des paroles qui tiennent (16 déc., nuit)

**L'auteur choisit les prises du film.** Chaque plan peut avoir plusieurs versions animées (v1, v2…). Le
nouveau panneau « Montage » les montre côte à côte. Pour chaque plan, l'auteur garde celle qu'il préfère ou
retire le plan du film. Un plan retiré ne coûte plus de calcul : la vérification et la fabrication le
sautent. Le film est ensuite monté avec ces choix. Chaque version garde ses propres temps de parole, pour
qu'une version plus ancienne soit coupée sur ses mots à elle.

**Un clip vide ne revient plus.** Au montage du Marché de Noël, le plan 8 pointait vers un fichier de 0 octet :
l'écriture du clip avait été interrompue à 13 h 39, et le vérificateur était revenu dessus. Désormais :
- un clip vide n'est jamais enregistré comme version ;
- le vérificateur ne revient jamais à une version vide ;
- le montage nomme le plan fautif.

L'auteur préférait justement cette version perdue. Elle n'était pas perdue pour de bon : ComfyUI garde chaque
vidéo brute qu'il produit. Il a suffi de retrouver celle dont la première image est l'image de départ du plan.
Elle portait un autre numéro, le plan ayant été renuméroté depuis. On a ensuite refait son ambiance sonore et
remonté le film.

**Les paroles suivent le pseudo-scénario.** L'auteur avait retouché des répliques, mais la chanson 4 a été
composée sur les anciennes. Les paroles sont maintenant réécrites dès que les répliques du scénario ont changé
depuis, et le panneau le signale.

**Des paroles qu'on comprend.** La version 5 sonnait bien, mais ses paroles étaient ratées :
- la première phrase n'était pas chantée ;
- le refrain devenait « je suis prête à tout pour sauver taleum » ;
- Whisper ne retrouvait que 67 % des lignes.

La cause tenait dans un compte. Le parolier avait placé 24 lignes dans 35 mesures, soit 1,9 s pour chanter
jusqu'à 12 syllabes. Il visait la durée demandée, 55 à 75 s. Pressé, le compositeur avale des lignes et fond
les deux répliques du refrain, chantées par deux personnages, en une phrase qui ne veut rien dire. La version
4, avec 18 lignes en 88 s, était comprise à 99 %. Quatre corrections :
- chaque ligne chantée reçoit 2 mesures, imposées par le code plutôt que demandées au parolier ;
- la limite de durée disparaît : comme pour les dialogues, on ne presse pas les répliques pour tenir un temps ;
- le refrain est une seule réplique courte, reprise mot pour mot ;
- ACE-Step reçoit 20 s pour son intro, qu'on coupe ensuite.

Une composition ne prend qu'une quinzaine de secondes. Chaque version en essaie donc jusqu'à trois et garde
celle que Whisper comprend le mieux, première ligne comprise. L'auteur n'écoute que des versions déjà
vérifiées.

**Un compositeur plus gros chante mieux les paroles.** Le banc a fait composer les mêmes paroles (D) au modèle de
l'application, ACE-Step turbo (2 milliards de paramètres, 8 étapes), et à ses deux grands frères de 4 milliards :

| Modèle | Paroles comprises (3 tirages) | Calcul par chanson |
|---|---|---|
| turbo 2B, 8 étapes | 62 à 82 % (6 compositions) | ~15 s |
| XL turbo 4B, 8 étapes | 51, 92, 84 % | ~20 s |
| XL SFT 4B, 50 étapes | 98, 94, 98 % | ~52 s |

Le modèle SFT, non distillé, prend trois fois plus de temps mais ne perd presque plus de lignes. Reste à
l'oreille de l'auteur de juger le son. Pour l'instant, sa préférée reste la version 4, composée par le turbo,
pour la musique et la diction.

**Une voix par personnage (en test).** ACE-Step chante tout d'une seule voix. Le banc d'essai
`scripts/music_bench.py` sépare le chant de l'orchestre, puis retrouve où chaque réplique est chantée. Il
convertit ensuite chaque passage avec la voix de son personnage (Seed-VC, YingMusic-SVC, Vevo2) et remixe.
Premier essai, avec Seed-VC sur la version 4 : les voix changent bien de personnage. Mais une ligne de
Marine peut encore partir avec la voix de Léna quand le compositeur l'a chantée au mauvais endroit.

**Ce que l'oreille dit, et ce que la mesure confirme.** L'auteur a écouté les essais :
- XL SFT : bonne musique, mais des voix « métalliques, comme en plus basse résolution ». La mesure le
  confirme : trop d'aigus entre 8 et 12 kHz et presque rien au-dessus de 16 kHz (−48 dB, contre −28 dB pour
  turbo). Baisser le CFG de 7 à 4 n'y change rien : c'est le modèle lui-même.
- Version 1 (turbo) : la plus agréable, les autres « font trop IA ».
- Voix des personnages : Seed-VC, YingMusic-SVC et Vevo2 ne tiennent pas la route. On reconnaît un peu les
  personnages, mais c'est pénible à écouter.

Ces convertisseurs « zéro donnée » ne reçoivent qu'un court extrait (7 s pour Léna, 43 s pour Marine). Ils
partent en plus d'une voix séparée d'un mix plein de guitares saturées. Dernier essai sans entraînement : donner
au compositeur l'extrait de voix comme timbre de référence. ACE-Step attend là un morceau de musique, pas une
voix parlée : il ne chante plus que le refrain en boucle (turbo, 26 % des paroles), voire plus rien (XL SFT).

La prochaine piste demande des données : entraîner un modèle de voix par personnage (RVC), sur 10 à 20 minutes
de voix propre chacun.

### Pourquoi la version 1 reste la meilleure, et faire de la place pour d'autres modèles (16 déc., nuit)

**La version 1 est la plus vivante.** Les versions 1 à 3 ont été composées avec les mêmes réglages et les
mêmes paroles ; seul le tirage change. La mesure du volume met pourtant la 1 à part :
- sa plage de volume (LRA) est la plus large, 5,5 LU, contre 2,2 pour la version 5, la plus plate ;
- son volume varie le plus d'une seconde à l'autre (écart-type de 5,5 dB, contre 3,3 à 4,5 pour les autres).

Une chanson qui respire, avec des passages calmes et des montées, sonne moins « IA » qu'un bloc au même volume
du début à la fin. Autre différence : c'est la seule version qu'on entend en entier. Les suivantes sont
coupées une mesure avant la voix, pour qu'elle arrive en moins de 3 secondes, et perdent l'intro qui installait
le morceau. Enfin, les versions 5 à 7 serraient leurs lignes (une mesure par ligne), ce qui écrase la musique.
Le choix automatique pourrait donc tenir compte de la dynamique, pas seulement des paroles comprises.

**Faire de la place.** La suppression du compte d'une autre utilisatrice, faite par l'auteur, a libéré 57 Go.
On a ensuite supprimé ce qui ne servait plus :
- les trois convertisseurs de voix écartés, avec leurs modèles (Seed-VC, YingMusic-SVC, Vevo2) ;
- ACE-Step XL turbo, moins bon que XL SFT sur tous les points ;
- deux décodeurs d'image orphelins ;
- l'environnement de VoxCPM, dont les modèles étaient déjà partis ;
- des installateurs de logiciels déjà installés.

Résultat : 108 Go libres, au lieu de 17. Tout le reste sert à l'application : chaque gros modèle de ComfyUI
est référencé par sa configuration.

Côté Windows (400 Go, dont 137 utilisés), deux précautions :
- Windows est en veille prolongée (démarrage rapide) : écrire sur son disque depuis Linux risquerait d'abîmer
  des fichiers. Rien n'y a été touché.
- Sa partition de récupération sépare Windows de Linux : réduire Windows ne peut pas agrandir Linux
  directement. La place libérée deviendra plutôt un second disque de données pour Linux.

### Un carnet d'idées : noter à la volée, lancer quand la carte est libre (17 déc.)

L'auteur a des idées d'épisodes au fil de la journée, souvent pendant que la carte fabrique autre chose. La page
**Idées** les garde : une phrase ou deux, notée en quelques secondes. Quand il veut, un clic sur « Écrire le
scénario » donne l'idée au même agent que la page Actualité. Il l'étoffe en pseudo-scénario en suivant les mêmes
règles de la série : ouverture par une personnalité réelle, fin en boucle, langue d'aujourd'hui.

Trois choix :
- **On ne bloque pas la page.** Le scénario s'écrit en arrière-plan. Si la carte est occupée (une fabrication, un
  entraînement), il prend son ticket dans la file et passe entre deux plans. La page dit si la carte est libre.
- **Rien n'est créé sans validation.** L'auteur relit la proposition. Il peut en demander une autre, avec des
  consignes, ou la valider. Seule la validation crée le projet et les nouveaux personnages, exactement comme depuis
  l'Actualité (le code de création est désormais commun aux deux pages).
- **Les personnages nommés sont reconnus**, même par un nom court (« Le Pen » pour Marine Le Pen), et passent
  directement au casting proposé à l'agent.

### Chercher le bon compositeur : ce que l'oreille a gardé (17 déc.)

Les mêmes paroles ont été composées par plusieurs modèles, puis notées par l'auteur.

**Écartés :**
- **Les conversions de voix.** Seed-VC, YingMusic et Vevo2 avaient déjà été écartés. RVC suit le même chemin, même
  entraîné sur 40 minutes de discours réels de Marine Le Pen et 15 minutes de la voix de Léna : « inaudible ».
  Reprendre la voix après coup abîme le chant. La voix doit venir du compositeur lui-même.
- **LeVo 2 (Tencent).** Il ne chante que 55 à 61 % des paroles. Il a fallu quatre corrections pour le faire tourner
  (nom de dossier, fichiers de poids refusés par la nouvelle version de torch, un fichier laissé sur GitHub, une
  bibliothèque manquante).

**Les pistes :**
- **ACE-Step turbo, avec la vraie voix de Marine en référence.** L'auteur l'a trouvé « pas mal ». Mais il ne chante
  qu'un tiers des paroles (28 à 36 % sur trois tirages) : le refrain tourne en boucle.
- **HeartMuLa 3B (Apache).** Il chante « très bien » (90 à 92 % des paroles comprises), mais pas dans le style
  demandé. On lui envoyait la longue description d'ACE-Step, alors qu'il lit des étiquettes courtes, un seul genre en
  tête (« rock,female,electric guitar,drums… »). D'où trois nouveaux essais : étiquettes courtes, version RL de
  janvier 2026 (entraînée pour mieux suivre le style), et « metal » au lieu de « rock ». Tous gardent 91-92 %.

L'auteur note désormais chaque essai de 0 à 5 étoiles dans le panneau Musique. Un classement montre les meilleurs et
les pires : c'est lui qui décidera du compositeur.

### Le mode Musique : le metteur en scène écoute la chanson (17 déc.)

L'auteur a validé HeartMuLa pour avancer. Ses critères : deux voix distinctes, une bonne musique, des paroles
qu'on comprend, des voix pas métalliques. Le timbre exact des personnages compte moins.

HeartMuLa devient le compositeur de l'application : HeartMuLa 3B RL, avec des étiquettes courtes. Comme avant, trois
compositions au plus par version, et Whisper garde celle qui chante le mieux les paroles.

**Le mode Musique.** Un projet est désormais en mode Histoire ou en mode Musique. En mode Musique, une étape
« Chanson » vient avant le découpage, et le découpage part de la musique, plus du scénario seul. Le mode Musique
s'écrit en quelques lignes : il hérite du mode Histoire et n'ajoute que ses règles (rythme épique, lignes chantées,
spectaculaire).

**Écouter avant de découper.** Un modèle de langage n'entend pas le son. On lui décrit donc la chanson, mesurée :
- **où chaque ligne est chantée**, et par qui : Whisper, déjà utilisé pour noter les versions ;
- **les moments sans paroles**, à remplir ;
- **l'énergie de chaque moment**, comparée au reste du morceau : calme, forte, pic, montée, et l'« explosion »
  quand la musique éclate après un moment calme.

Le metteur en scène écrit un plan par moment, et ne choisit ni la durée ni les paroles : elles viennent de la
chanson. Les moments sans paroles reçoivent une action qui fait avancer l'histoire. Le plan le plus spectaculaire
tombe sur une explosion de la musique. La caméra reste lente : la grandeur vient du cadre, de la lumière et du ralenti.

**Moins de moments sans paroles.** Le parolier a maintenant une limite : deux sections instrumentales au plus, et
la chanson finit sur la voix.

**Choisir son compositeur, une minute au plus.** À l'étape Chanson, l'auteur coche les compositeurs : nos trois
meilleurs, HeartMuLa 3B RL, HeartMuLa 3B et ACE-Step turbo. Chacun compose 3 versions, puis l'auteur les note et
choisit. Une chanson dure désormais une minute au plus. Si toutes les répliques n'y tiennent pas, le parolier garde
celles qui racontent l'histoire et le gag, mot pour mot : on retire des répliques entières, on n'en raccourcit
jamais une.

**On ne coupe jamais la musique, et elle boucle.** La minute se règle en amont, dans les paroles et la composition.
Une version n'est jamais tronquée : couper une chanson à 60 s tombait au milieu d'un solo et perdait la chute. La
boucle se joue à trois endroits :
- **Les paroles.** La dernière ligne relance la première (une question, un défi auquel la première répond), et la
  chanson finit sur la voix, sans outro ni accord tenu.
- **Le son.** La version dure un nombre entier de mesures depuis son départ, sans fondu de fin : au retour de la
  boucle, la musique retombe sur le temps.
- **L'image.** Le dernier plan finit sur l'image de départ du premier : même lieu, même cadre, même pose.

**Prochaine étape.** La fabrication d'un clip : la voix chantée découpée plan par plan pour les lèvres, et le film
monté sur la chanson.

### Machine et organisation

- **Une seule carte de 24 Go** pour le modèle de langage (22 Go), les images, la vidéo et les lèvres : chaque
  étape libère la carte avant la suivante (ComfyUI et Ollama déchargés).
- **Place disque** : 122 Go libérés en supprimant les modèles écartés (Wan 2.2, FLUX 2 dev, FLUX 2 klein).
- **Tout se teste sur des copies** avant de toucher au projet, et les bonnes prises sont gardées : on ne
  regénère que ce qui a été jugé raté.

## Prochaines étapes

- Données de fine-tuning : voir [DONNEES_FINE_TUNE.md](DONNEES_FINE_TUNE.md) (vidéos Gemini sur clé USB, journal des corrections à terminer).
- Regarder « Le Planning de la Cour » (`output/episodes/episode-5-planning-de-la-cour/`) : est-ce que les plans
  courts à un seul personnage marchent mieux que l'épisode 4 ?
- Enchaîner tous les plans LTX avant les lèvres, pour ne pas recharger les modèles à chaque plan (environ
  8 min par plan aujourd'hui). La LoRA vidéo est désormais réglée sur la fiche du personnage.
- Plus tard : un gros plan peut devenir une scène séparée dès le découpage (champ / contrechamp).
- Découpage : regrouper les phrases d'un même personnage dans un plan, garder les échanges rapides à deux
  dans le même cadre ; reprendre les principes de « bot_cut » (projet de découpe de vidéos YouTube de
  l'auteur, sur son portable).

### Des personnages qui bougent en rythme (17 déc.)

Dans un clip, les personnages doivent pouvoir hocher la tête ou danser sur la musique. Chaque plan a maintenant une
case « En rythme » (étape Scènes, mode Musique). Le metteur en scène la coche lui-même sur les refrains et les
moments forts, et l'auteur peut la changer. Quand elle est cochée, le prompt vidéo demande « bouge en rythme, la tête
qui hoche, les épaules qui balancent ».

Un modèle vidéo ne compte pas les temps : un prompt seul donne un mouvement régulier, pas calé sur le morceau. Le
vrai levier, c'est le son. LTX-2.5 génère l'image en écoutant la piste qu'on lui impose. Pour un clip, cette piste
sera le passage de la chanson avec la batterie, et non la voix seule comme pour un épisode parlé, pour que les coups
de tête tombent sur les temps. Les lèvres seront ensuite recalées sur la voix séparée de l'orchestre. Ce sera à
vérifier sur un premier plan.

### Le découpage du clip, écouté et recoupé par l'auteur (17 déc.)

Sur Le Boulet, le découpage suivait bien la chanson : 35 moments, 35 plans, à la durée de la musique. Mais trois
choses n'allaient pas.

- **Les moments sans paroles n'avaient pas d'image.** HeartMuLa ne suit pas la structure écrite : il a fait une pause
  de 13 s après le 2e refrain, puis une de 27 s au milieu du dernier couplet, et n'a jamais joué le solo ni le break
  prévus. Le metteur en scène ne recevait donc aucune image du parolier pour ces moments, et il a inventé du
  remplissage (« atmosphère quasi religieuse »). Désormais, une pause que le compositeur a créée reçoit l'image d'une
  partie instrumentale qu'il n'a pas jouée : le solo (« Marine regarde le boulet comme un trophée ») pour la
  première, le break (« le boulet s'écrase sur le sol ») pour la seconde.
- **Les images du parolier étaient affadies.** « Marine fait tournoyer le boulet » est devenu « une main posée sur
  la hanche, un geste vers le boulet ». La règle du metteur en scène dit maintenant que l'image prévue est imposée,
  comme une indication de l'auteur : le premier plan qui la porte montre son action exacte.
- **Le refrain chanté par le chœur (« Gang ») disparaissait des plans.** Le chœur ne fait pas partie du casting, et
  ses lignes étaient retirées. Elles restent maintenant dans leur plan, comme une voix off : personne ne les chante
  à l'image. Le tableau du découpage montre aussi ce qui est chanté sur chaque plan, et à quel moment.

L'auteur peut écouter chaque moment seul et recouper la chanson lui-même : déplacer une coupure, couper un moment
en deux, en fusionner deux. Chaque modification est prévisualisée sans rien enregistrer. Une fois le découpage
validé, seuls les plans dont le moment a changé sont réécrits par le metteur en scène. Les autres gardent leurs
images et leurs vidéos.

### Le compositeur chante deux fois : retrouver les lignes reprises (17 déc.)

L'auteur a remarqué qu'au plan 26 de Le Boulet, Marine chante alors que le découpage l'avait classé « sans paroles ».
HeartMuLa ne suit pas la chanson à la lettre : après « C'est une simple formalité », il reprend tout un bloc (« alors
j'assume », le refrain de Gang deux fois, les quatre lignes de Léna), puis chante « C'est une simple formalité,
administrative ». Le placement des paroles ne pose chaque ligne écrite qu'une seule fois, si bien que toutes ces
reprises étaient devenues 27 s de « solo ».

Désormais, l'écoute réécoute chaque passage sans paroles, seul. Sur la chanson entière, Whisper colle les phrases
entre elles et a manqué le bloc repris une fois sur deux. Les mots entendus sont ensuite alignés sur les paroles
écrites, ligne par ligne. En cas d'égalité, la ligne qui suit dans la chanson l'emporte : un refrain repris
revient au chœur, pas au couplet qui le cite. Deux défauts de Whisper sont corrigés : il coupe « j'assume » en
« j » + « 'assume », et il invente « Sous-titres réalisés par… » sur la musique, ce qui ne correspond à aucune
ligne et est donc ignoré. « administrative », entendu « innovative », est rattaché à sa ligne.

Sur Le Boulet, 8 moments sont retrouvés chantés (marqués « reprise »), et le vrai solo (68 à 75 s) garde son
image. Un bouton refait seulement les 11 plans qui ne correspondent plus ; les autres gardent leurs images.

### Qui a raison dans l'épisode ? (17 déc.)

Une idée de l'auteur, où Jordan Bardella devait avoir raison, est revenue retournée : Bardella exposait sa thèse,
puis Léna la démontait et avait le dernier mot. Ce n'était pas seulement le penchant du modèle. La bible de la série
fait de Léna la voix du bon sens, qui « a presque toujours le dernier mot », et la règle de fin lui fait placer sa
pique « adressée au politique ». Les consignes de l'auteur ne passaient qu'avant l'angle de l'idée, pas avant ces
règles.

Chaque idée et chaque projet ont maintenant un réglage « Qui a raison ? ». Par défaut, c'est Léna, comme dans la
série. Si l'auteur choisit un autre personnage, tous les agents (scénario, analyse, découpage) lisent une section
prioritaire : l'épisode défend son point de vue, Léna ne le contredit plus (elle peut être sceptique puis se laisser
convaincre, ou être son alliée), et sa pique finale vise ce que l'épisode dénonce. Les consignes de l'auteur passent
aussi avant les opinions du modèle. Les règles de la satire restent : aucun fait inventé qui pourrait passer pour
vrai, aucun propos haineux envers un groupe.

### Le mode Musique remis dans l'ordre du travail (17 déc.)

Les demandes de l'auteur se sont empilées au fil de la journée, et l'onglet Chanson était devenu un « plat de
spaghetti » : des boutons qui faisaient plusieurs choses à la fois, deux tableaux qui répétaient les paroles, deux
boutons « découper en scènes ». Le parcours a été repris pour suivre le travail dans l'ordre, avec à chaque fois un
seul bouton mis en avant : la prochaine chose à faire.

- **Chanson** : trois étapes numérotées. 1. Les paroles : le parolier les écrit, sur un bouton à lui. 2. Composer :
  les versions sont composées sur ces paroles. 3. Écouter et choisir. Avant, composer pouvait réécrire les paroles
  en silence quand le pseudo-scénario avait changé : l'auteur ne savait plus quelles paroles il écoutait.
  Désormais, l'application refuse de composer sur des paroles périmées et demande de les réécrire d'abord.
- **Découpage** : un seul bouton, qui change selon l'état : « Créer les N plans », puis « Mettre à jour les plans :
  X à réécrire, Y gardés », puis « passer aux scènes → ». Le découpage à la main se cache derrière « Modifier le
  découpage » et s'enregistre tout de suite. Les plans qui ne suivent plus la chanson sont marqués « à réécrire ».
- **Scènes** : ce qui touche à la musique est regroupé sur une ligne sous le résumé (écouter le moment, « En
  rythme », « Pas de mouvement de lèvres »). L'onglet Voix disparaît, puisque la voix est la chanson.

Un bug est apparu en chemin. Le chœur (« Gang »), passé en voix off, était refusé par la vérification du découpage
(« parlent sans être au casting »), si bien que la mise à jour des plans échouait après trois relances. Le chœur
est maintenant admis. La limite de deux personnes qui parlent ne s'applique plus en mode Musique, puisque les
lignes viennent de la chanson.

Leçon de méthode : modifier le code du serveur pendant qu'une requête de l'auteur tourne a bloqué l'application
18 minutes, parce que le rechargement attend la fin des requêtes en cours. Les changements du serveur sont donc
d'abord testés sur une copie du dépôt, puis appliqués seulement quand l'application est inactive.

### Animer un plan sur la chanson (17 déc.)

Les premières animations du mode Musique passaient par le chemin du mode histoire : le modèle vidéo inventait une
voix parlée, et les lèvres ne suivaient pas la chanson. L'auteur a jugé ces vidéos ratées. Un essai sur le plan 1
de Le Boulet a donc repris la méthode de la production, qui impose à LTX-2.5 la voix de chaque politique : cette
fois, la bande-son imposée est le moment de la chanson sous le plan. LTX fabrique l'image autour, et Marine chante
bien sa ligne (2 minutes de carte graphique pour 3,4 s en 720p). L'auteur a validé : « c'est très bien ».

C'est maintenant le bouton « Animer » du mode Musique. Chaque plan reçoit son moment de la chanson, un peu plus
long que le plan, parce que LTX fabrique les images par blocs de 8. Le prompt dit « chante sur la musique » et ne
décrit plus de voix. La chanson d'origine est replacée comme son de la vidéo. Un chœur hors champ ou une ligne
« Pas de mouvement de lèvres » s'entend dans la chanson, mais personne ne la chante à l'image.

Le premier essai avait gardé la bouche fermée. L'agent qui adapte le mouvement à l'image avait écrit « les lèvres
serrées » en voyant un visage silencieux. Il sait désormais que la ligne est chantée.

### Une chanson qu'on aime lance un nouveau projet (17 déc.)

Sur le banc d'essai de Le Boulet, l'auteur a noté 5 étoiles une composition de 2 min 12, alors que l'épisode était
déjà découpé sur une autre. Chaque chanson, version ou essai, a maintenant deux liens :
- « télécharger », pour récupérer le fichier ;
- « nouveau projet », qui crée un projet avec la même histoire (pseudo-scénario, casting, bible, réglages), sans
  les plans. La chanson y est déjà choisie, avec ses paroles et les images prévues par le parolier : on passe
  directement au découpage.

### Les consignes de l'auteur passent avant les agents (17 déc.)

Quatre fois dans la même après-midi, un agent a adouci ou retourné ce que l'auteur avait écrit :
- **Le découpage sur la chanson** suivait les images du parolier, pas le plan minuté que l'auteur avait écrit dans
  son pseudo-scénario (« 0:19 Léna se lève dans le public… »). Désormais, chaque moment de la chanson prend
  l'indication de son temps, et le metteur en scène la suit. Une dernière indication sans heure de fin dure tant
  que le chant ne change pas.
- **L'idée sur les marchés de Noël** était un raisonnement par l'absurde (« si on avait un problème d'extrême
  droite, on protégerait les mosquées »). Le modèle l'a lue au premier degré et a fait défendre l'inverse à
  Bardella. L'agent écrit maintenant d'abord sa lecture de l'idée, affichée à l'auteur au-dessus du scénario. La
  thèse est portée par le personnage « qui a raison ».
- **La scène 8 de Le Boulet** : « fait tournoyer le boulet au-dessus de sa tête » est devenu « tient le boulet »
  dans l'image, puis « le brandit » dans l'animation, parce que le chat lui prenait un bras. L'image d'une action
  la montre désormais engagée. L'agent du mouvement ne remplace plus l'action principale : si l'image l'empêche,
  il le signale et écrit quand même l'action.
- **« En rythme »** ajoutait une phrase en fin de prompt, après « se tient droite comme un monument ». La danse
  passe maintenant en tête du prompt, en mots clairs, et l'agent du mouvement la décrit.

Le personnage de Marine imposait aussi son chat et ses menottes dans chaque image, parce que sa tenue les
décrivait « toujours ». Ses images de référence ont été nettoyées. Le chat reste un trait connu du personnage,
utilisable quand une scène s'y prête.

Deux suites le même soir :
- **Un visage qui a dérivé est redessiné, pas abandonné.** Quand la fin d'un plan sert de départ au suivant et
  que le visage ne ressemble plus assez au personnage, l'application repartait jusqu'ici de l'image dessinée du
  plan précédent, et l'enchaînement était perdu. Elle garde maintenant la dernière image telle quelle, et
  redessine seulement le visage qui a dérivé, deux essais au plus, en gardant le meilleur. Un visage qui tient
  (Léna, entre les scènes 31 et 32) n'est pas touché. Piège rencontré : le visage, redessiné en plus grand pour
  les détails, n'était plus détecté par la mesure de ressemblance. Il est donc ramené à la taille de l'image
  avant d'être mesuré.
- **« Faire suivre les prompts » connaît la règle de l'action engagée.** La règle n'était donnée qu'à l'agent du
  découpage. Relancé sur la scène 8, l'agent qui réécrit les prompts avait corrigé le mouvement mais laissé
  « holding the iron ball » dans l'image. Les deux agents partagent maintenant la même règle.

### Des mouvements explicites, et un visage qu'on redessine à la main (17 déc., soir)

En regardant les plans de Le Boulet côte à côte, l'auteur a vu que tout se joue dans le prompt d'animation :
- la scène 2 (« slow heroic walk, chest out, chin high, dragging the ball with pride ») est pleine d'énergie ;
- la scène 3 (« Marine is singing ») reste figée ;
- la scène 19, où l'auteur avait mis un emoji 🤏 dans ce qui se passe, est devenue un geste précis (« elle pince le
  pouce et l'index »), très bien animé.

Tous les agents qui écrivent un mouvement suivent maintenant la même règle : le découpage, le metteur en scène, le
mouvement adapté à l'image, et « faire suivre les prompts ». Ils écrivent des gestes explicites, dans l'ordre du
plan : le corps, la tête, les mains, le visage, avec leur ampleur. Deux à quatre gestes s'enchaînent sur la durée du
plan, avec des verbes concrets, jamais un état vague. Un mouvement vague existant est à réécrire.

La scène 3 révélait aussi un oubli : c'était une ligne du chœur, perdue dans le plan. Sans paroles, les lèvres
n'avaient rien à suivre.

Sur les plans enchaînés, l'auteur préfère le mouvement continu à une coupe vers une image redessinée, parce que les
images dessinées finissent par toutes se ressembler. Il garde donc l'enchaînement et répare le visage :
- un bouton « Redessiner le visage de … » reprend la fin de la vidéo précédente et redessine ce visage d'après les
  images de référence, sans attendre que la mesure le juge nécessaire ;
- l'écran d'un plan enchaîné tient maintenant en une ligne (d'où part la vidéo) et deux boutons, au lieu de trois
  messages empilés.

### Retoucher une image avec ses mots (17 déc., soir)

Deux demandes de l'auteur ne se faisaient pas depuis l'app :
- scène 13 : « mets Marine à la place de ce monsieur … on garde tout, on remplace juste le personnage » ;
- scène 20 : « l'ÉNORME boulet, comme dans la scène 1 ».

Redessiner l'image à partir de son prompt aurait tout changé. L'onglet Image a donc un nouveau panneau,
« Retoucher l'image » : l'auteur écrit en français ce qui change, coche les personnages à reproduire, et peut
désigner l'image d'une autre scène comme modèle. Un agent traduit la demande en consigne précise pour le modèle
d'image, qui modifie l'image existante et garde le reste. L'ancienne image reste dans les versions. Sur un plan
enchaîné, l'image retouchée reste « la fin de la vidéo précédente », donc l'animation la garde.

Le visage redessiné d'un plan enchaîné avait un défaut : la consigne « garde la même expression, la même bouche et
les mêmes yeux » faisait recopier l'image, yeux mi-clos compris. Elle demande maintenant un visage nettement
reconnaissable, aux yeux grands ouverts. Elle ne garde que la place de la tête et l'ouverture de la bouche, pour le
chant.

### Les lèvres en retard sur les plans courts : un démarrage anticipé (17 déc., nuit)

Sur l'épisode 10, les lèvres décrochaient sur les scènes 5, 10, 16, 27 et 28 : toutes durent 2 s au plus, alors que
les plans réussis (2, 19) dépassent 3 s. Le modèle vidéo met un temps à « entrer » dans la voix imposée, et sur un
plan court ce temps de chauffe mange une bonne part du plan. Essai sur la scène 5 : on génère la vidéo une demi-seconde
avant le moment de la chanson, puis on coupe cette demi-seconde et on repose la chanson par-dessus. L'auteur a validé
(« garde ce correctif pour l'appliquer partout »). C'est désormais la règle pour chaque plan chanté. Sur un plan
enchaîné, l'image de départ est prise juste avant la partie coupée de la vidéo précédente, pour que le raccord tombe
pile.

### Ce que l'analyse de la chaîne a changé dans l'écriture (17 déc., nuit)

L'auteur a reçu une analyse de ses vidéos (rétention sur TikTok). Ce qu'elle confirmait était déjà en place :
accroche immédiate, pas de carton de titre, fin en boucle, plans courts. Les nouveautés sont entrées dans les agents
et dans la bible de la série (page Série) :
- deux nouvelles sections de la bible, « Le sujet » (une situation du quotidien tordue par l'actualité, une phrase
  « Dans ce royaume, … ») et « Le déroulé de l'épisode » (choc, règle, escalade, deuxième escalade, chute, du nouveau
  toutes les 2 à 3 s, on coupe juste après la chute) ;
- l'ouverture : l'anomalie en mouvement dès la première image, une première réplique de 8 mots au plus, quatre
  mécaniques (règle absurde, puissant dans le quotidien, conflit déjà lancé, révélation), une liste de ce qui est
  interdit dans les 3 premières secondes ;
- l'agent de scénario écrit d'abord la situation, essaie cinq accroches qu'il note, et développe la meilleure.
  L'application vérifie qu'il l'a fait ;
- un critique relit chaque scénario avant génération sur une grille de 8 critères notés sur 2. Sous 12/16, ou avec un
  0 à « l'anomalie se comprend sans le son » ou « une question précise », le scénario est réécrit une fois avec ses
  remarques, et le meilleur des deux est gardé. La note s'affiche sous la proposition ;
- des garde-fous en plus dans la satire : pas de faux soutien, pas d'humiliation, une parodie évidente, ne pas copier
  d'autres créateurs, vérifier le fait à la source.

Les sous-titres et la légende restent à la main de l'auteur. La durée visée du mode dessin animé passe de 60 s à 20 s
(15 à 25 s), comme le recommande l'analyse, et reste modifiable.

### Le clip se monte depuis l'app (17 déc., nuit)

En mode Musique, l'onglet Export disait que la fabrication du clip n'était « pas encore branchée ». Il suffisait
pourtant de mettre les plans bout à bout : chaque plan est déjà animé sur son moment de la chanson. Il restait trois
précautions à prendre :
- chaque plan garde exactement les images de sa place sur la chanson, comptées sur les images du film, pour que les
  arrondis ne s'additionnent pas d'un plan à l'autre ;
- un plan sans vidéo, ou sorti du montage, tient l'image du plan précédent au lieu de disparaître : sinon tous les
  plans suivants arriveraient en avance sur leurs paroles ;
- la chanson est posée une seule fois, entière, sous l'image, au lieu d'être recollée à partir du son de chaque plan
  (des morceaux de son recollés finissent par traîner derrière les lèvres, on l'avait vu sur le film de Lisnard).

L'onglet Export a maintenant un bouton « Monter le clip ». Premier montage : Le Boulet de la République, 96,75 s,
monté en 2 min 20 sur le processeur pendant que la carte continuait d'animer. Sur les 34 plans, le son du clip
retombe sur la chanson du film à 0 ms près.

### Choisir les plans du clip, et finir un plan sur une image donnée (17 déc., nuit)

- En mode Musique, le panneau Montage est revenu dans l'onglet Export. L'auteur choisit la version de chaque plan ou
  le sort du montage ; le clip se monte avec ces choix. Un plan sorti laisse l'image du plan précédent à l'écran,
  pour que les suivants restent calés sur leurs paroles.
- L'image de fin d'un plan sert bien à LTX : la vidéo finit dessus. Le panneau disait le contraire, c'est corrigé.
  Scène 13 du Boulet : Marine se redresse en fin de plan, et LTX inventait un visage qu'il n'avait jamais vu. L'image
  de fin est la dernière image d'une version dont l'auteur aimait le jeu, avec le visage de Marine redessiné. La tête
  est d'abord floutée, sinon le modèle d'image recopie le visage qu'il voit (ressemblance 0,44, contre 0,72 à 0,80
  une fois floutée).

### Le personnage à l'image ne chante plus les paroles de l'autre (17 déc., nuit)

Marine chantait le début de « C'est quoi ce truc » de Léna, et Léna ne disait pas « seum » : c'était Marine, au plan
suivant. Whisper, qui écoute la chanson entière avec la musique, plaçait les changements de chanteur jusqu'à 1,7 s
trop tôt ou trop tard. Deux corrections :
- chaque changement de chanteur est réécouté seul, 2,5 s de chaque côté. Sur un extrait court, Whisper date les mots
  correctement, à une réserve près : il étire parfois un mot sur le silence qui le précède, alors on prend son attaque
  0,45 s avant sa fin ;
- dans le son envoyé à LTX, les paroles d'un personnage qui n'est pas à l'image sont coupées. Le personnage à l'écran
  ne peut plus mimer celles de l'autre, même quand l'autre chante hors champ. Le chœur reste : le personnage à
  l'image le chante avec lui.

### Les coupes sur les mesures (17 déc., nuit)

L'auteur a montré un clip dont le rythme lui plaisait. Mesuré : chaque plan y dure 2 ou 4 mesures (3 ou 6 s), la
coupe tombe sur la mesure juste avant le temps fort, et chaque plan porte une phrase entière, souvent deux. Chez
nous, les plans duraient de 0,8 à 2 s, coupés là où Whisper croyait que la ligne finissait. Or tous les plans aux
lèvres ratées faisaient moins de 2 s.

Le découpage automatique coupe maintenant sur les mesures :
- les mesures sont trouvées sur l'audio, en cherchant la grille des temps qui tombe sur le plus d'attaques de notes ;
- un plan dure un nombre entier de mesures, de préférence 2 ou 4, entre 3 et 7,5 s, et ne coupe jamais une phrase ;
- un nouveau chanteur a son plan qui commence sur la mesure la plus proche de son premier mot, jusqu'à 0,4 s après
  (la levée), sinon sur le temps le plus proche, sinon sur le mot lui-même ;
- chaque horaire de la liste de plans de l'auteur devient une coupe, recalée sur la mesure la plus proche.

Sur le tirage 1 du Boulet (129 bpm) : 29 plans de 2,8 à 8,4 s au lieu de 42 moments de 0,6 à 5 s.

### Finir le clip avant la chanson, et faire chanter quelqu'un d'autre (17 déc., nuit)

- La chanson du tirage 1 dure 2:14, l'auteur arrête le clip à 1:25. Une ligne « 1:25 fin » dans le pseudo-scénario
  arrête le découpage sur la mesure la plus proche. Le montage s'arrête avec le dernier plan, et la musique part en
  fondu sur 1,5 s.
- L'auteur fait chanter à Bardella une ligne de la voix de Léna (« C'est courageux »). La règle d'hier soir coupait
  dans le son envoyé à LTX les paroles d'un personnage absent du plan. Une réplique que la scène donne à quelqu'un
  qui est à l'image est maintenant gardée : c'est l'auteur qui décide qui chante.

### Un film téléchargé qui n'avait pas les bons plans (17 déc., nuit)

- L'auteur télécharge le clip du Boulet et y trouve la v3 de la scène 4, qu'il n'avait pas choisie.
- La cause : le film avait été monté à 19:43, et la v3 venait d'être générée à 19:40. Une nouvelle génération devient
  la version courante d'un plan. Le film ne se remonte pas tout seul quand on change ensuite de version, donc le
  fichier téléchargé gardait les plans de 19:43.
- Le correctif : au montage, le clip note quelle vidéo il a prise pour chaque plan. L'onglet Export compare cette note
  aux choix actuels. Si un plan a changé de version, ou est sorti ou rentré dans le montage, il affiche « Ce film date
  d'avant vos derniers choix (plans …) » et demande de le remonter.

### Un clip sur une vraie chanson, à travers les époques (17 déc., soir)

Le projet : un clip de l'auteur et de sa compagne, pour Noël, sur « D'or et d'étain » de Vianney. Le couple traverse
six époques : marins, Gaulois, poilu de 14-18, cow-boy et cavalière, boîte de nuit des années 80, et un concert entre
chaque époque. L'app ne savait faire que ses propres chansons. Ce qui a été ajouté :

- **Importer une chanson** (onglet Chanson, « Une chanson qui existe déjà »). Le fichier devient la chanson de
  l'épisode, entière, sur son horloge à elle : les temps du pseudo-scénario sont ceux que l'auteur entend. Whisper
  reconnaît les paroles et les découpe en phrases. On choisit qui les chante à l'image.
- **Le tempo mesuré sur le son**, pour toutes les chansons. On calcule l'autocorrélation des attaques, fenêtre par
  fenêtre, on prend la médiane, puis on l'affine sur toute la chanson. Résultats sur des tempos connus : 83, 128 et
  160 bpm retrouvés. **Découverte** : le tirage 1 de HeartMuLa joue à 156 bpm alors qu'on lui avait demandé 129. Ses
  coupes « sur les mesures » tombaient donc sur une grille fausse.
- **« 0:25 début »** dans le pseudo-scénario laisse l'intro de côté, comme « 1:25 fin » arrête le clip. Le début est
  calé sur la mesure, ou sur la mesure d'avant si une phrase chantée serait coupée. Le montage reprend la chanson à
  ce moment.
- **Une tenue par plan** : le découpage donne la tenue de chaque personnage quand le pseudo-scénario l'habille. Pour
  qu'elle ne change pas d'un plan à l'autre, tous les plans d'une même indication de l'auteur reprennent la tenue du
  premier.
- **Un film hors série** (case « Épisode de la série » décochée) : les agents ne reçoivent plus la bible de Dans le
  pétrin (Léna, satire, 1789). La boucle n'est plus demandée au découpage d'un clip qui ne boucle pas.
- **Un style « Réaliste — toutes époques »** (vrais visages, costumes de l'époque du plan) et un rythme « Romantique
  (ballade) » pour le mode musique.

### Une garde-robe par personnage, des lieux dessinés (17 déc., nuit)

Pour le clip des six époques, deux trous dans l'app.

- **Les tenues** : une fiche n'avait qu'une tenue, et un plan ne pouvait habiller quelqu'un autrement que par du
  texte. Le modèle d'image ne prend que quelques images de référence, et le costume dérivait d'un plan à l'autre. Une
  fiche a maintenant une **garde-robe** : chaque tenue a un nom, une description et une image du personnage qui la
  porte, dessinée par FLUX à partir de ses photos. Un plan qui nomme la tenue envoie cette image en premier : elle
  porte à la fois le visage et le costume. Le découpage voit la garde-robe et donne le nom exact de la tenue.
- **Les lieux** : un lieu de la bibliothèque n'avait d'image que si on en envoyait une. Personne n'a de photo d'un
  village gaulois ou d'une tranchée de 1915. Le bouton « Dessiner ce lieu » dessine le lieu vide d'après sa
  description, dans le style choisi. Tous les plans d'une époque partagent ainsi le même décor, et la scène de concert
  de 0:50 est la même qu'à 1:51.
- **Un raté à retenir** : mes mises à jour du serveur ont coupé les images 6 à 18 de l'épisode 11. Mon contrôle
  « l'app est libre » ne regardait que la file GPU. Or une série d'images y envoie ses travaux un par un, donc la
  file paraît vide entre deux images. Le contrôle regarde maintenant aussi l'état des scènes de tous les projets,
  deux fois à 30 s d'écart.
- **Un clip qui ne commence pas à 0:00** : le clip de Vianney démarre à 0:23,8, après l'intro de la chanson. Or chaque
  modification d'un plan recalculait les débuts à partir de 0:00, et toucher une durée aurait décalé tous les plans de
  24 s sur la chanson. Le premier plan garde maintenant son début, et les suivants s'enchaînent à partir de lui.

### Un début accrocheur (18 déc.)

L'épisode 11 paraissait moins nerveux que le clip de référence. Pourtant le tempo est le même (156 contre 160 bpm) et
la durée moyenne d'un plan aussi (4,8 contre 5,0 s). La différence est au début : 7,3, 6,5, 5,4 puis 6,5 s, pile
pendant l'accroche. Le découpage ne coupait jamais une phrase chantée, et les phrases tenues du début font 5 s.

- **Les 10 premières secondes** se coupent maintenant toutes les 2 mesures, quitte à couper une phrase tenue. Après,
  les phrases restent entières. Sur la chanson de l'épisode 11, les quatre premiers plans passent de 7,3 / 6,5 /
  5,4 / 9,6 s à 4,2 / 3,1 / 3,1 / 3,5 s.
- **Le plan idéal** passe de 4,5 à 3,5 s : plus de plans de 2 mesures, moins de plans de 4.
- **L'agent qui écrit la chanson** ouvre sur sa ligne la plus forte (le refrain, ou la réplique la plus drôle), avec
  des lignes courtes au début et l'énergie pleine dès la première mesure. Ses tags le disent au compositeur.

### Les visages d'abord (18 déc.)

Léa ne se ressemblait pas dans le clip de Vianney. En regardant ce qui partait vraiment au modèle d'image, on a
trouvé la cause. Son image de tenue, dessinée par FLUX, arrivait en premier avec la consigne « habille-la exactement
comme ça » ; or sur cette image son visage est minuscule et inventé. Ensuite ne partaient que ses 3 premières photos,
dont une prise de loin. Ses meilleurs gros plans ne partaient jamais, alors que le modèle accepte 10 images.

- Les photos passent maintenant en premier : 6 quand le personnage est seul à l'image, au lieu de 3.
- L'image de tenue vient après les photos, avec une autre consigne : « copie les vêtements et la coiffure, jamais le
  visage ; le visage vient des photos, reconnaissable au premier coup d'œil ».
- L'ordre des photos d'une fiche compte : les gros plans du visage d'abord, les photos en pied à la fin. Le bouton
  « mettre en premier » de la fiche sert à ça.
- **La lenteur des images** : 7 minutes pour un plan avec Baptiste seul, 13 à 20 avec les deux. La carte calculait
  bien à 100 % ; ce n'était pas l'agent resté chargé. Chaque image de référence partait à 1 mégapixel, et le modèle
  relit toutes ses références à chaque étape : son travail grimpe bien plus vite que leur nombre. Elles partent
  maintenant à 0,4 mégapixel, ce qui suffit pour un visage en gros plan.

### Lèvres coupées, voix coupée (18 déc.)

Dans le clip de Vianney, Baptiste chantait dans ses plans d'époque, où il ne doit pas chanter. Le plan avait bien
les lèvres coupées, mais le son envoyé au modèle vidéo gardait sa voix, parce qu'il était à l'image. Or LTX fait
chanter, sur la voix qu'il entend, celui qu'il voit. Un plan aux lèvres coupées ne reçoit plus aucune voix.

### L'explosion qui ne venait pas (18 déc.)

Au plan 11 du clip, Baptiste devait sauter dans une tranchée avec une explosion derrière lui. Dans la vidéo, il
marche. Le prompt du plan était bon, mais il finissait par « …, no background music ». LTX lit les mots et pas les
négations, donc l'app retirait les phrases qui parlent de musique. Ici tout le mouvement tenait dans cette phrase :
il n'est jamais parti au modèle. Neuf plans sur 27 étaient dans ce cas.

- L'app ne retire plus que « no background music », pas la phrase autour.
- Un plan aux lèvres coupées ne demande plus au modèle de chanter ou de parler (« sa bouche bouge, il chante »).
- Même une phrase qui parle de texte ou de musique ne perd que ce bout, et un mouvement ne peut plus partir vide.
- **Le bug était ancien.** D'après les prompts enregistrés avec les vidéos, le mouvement manquait dans 8 vidéos sur 18
  de l'épisode 11, 16 sur 21 du Planning, 19 sur 26 du Magicien du 49.3 et 14 sur 19 du Marché de Noël. Une partie
  des plans « mous » qu'on reprochait à LTX venait de là.
- La leçon : quand un plan ne fait pas ce qu'on lui demande, regarder d'abord le prompt réellement envoyé.

### Qwen contre klein (18 déc.)

Trois plans du clip (chevauchée, lasso, boîte de nuit), quatre façons de les dessiner : klein seul (l'actuel), Qwen
Image Edit seul, Qwen qui compose la scène puis klein qui redessine les gens, et la même chose avec un visage
retouché. La ressemblance est mesurée avec un modèle de reconnaissance faciale (1 = même visage).

- **klein** ressemble le plus (Léa 0,70 à 0,75) mais oublie des choses : au plan du lasso, ils sont à pied, les
  chevaux ont disparu ; en boîte de nuit, Léa porte un manteau au lieu de sa tenue des années 80.
- **Qwen** compose mieux : les chevaux galopent, le lasso est en selle, la tenue des années 80 est juste. Les visages
  ressemblent un peu moins (0,62 à 0,67), avec une image plus lisse, plus « vernie ».
- **Le mélange** est le pire : Qwen seul, sans les photos, invente d'autres visages (0,16 à 0,23), un cheval bleu, des
  meubles dans la prairie, un cadre de téléphone autour de l'image ; klein ne les rattrape qu'à moitié.
- **Une consigne contre l'aspect verni** (« pellicule 35 mm, peau mate avec ses pores, pas de reflets gras, couleurs
  sourdes ») change peu de chose : la peau reste lisse, et sur un plan, l'idée d'« appareil photo » a fait dessiner
  un écran de téléphone autour de l'image. Cet aspect vient plutôt de la version accélérée de Qwen (quelques étapes
  de calcul seulement) que du prompt.
- Le modèle d'image se choisit maintenant dans l'écran des plans, et chaque version garde le nom du modèle qui l'a
  faite. Les images du banc sont rangées dans les versions des plans 14, 18 et 22.

### Des LoRA vidéo pour chacun (18 déc.)

Les visages se perdent dans les vidéos (épisode 11). La LoRA vidéo de Léna avait fait passer sa ressemblance de 0,30
à 0,63. On en prépare une pour Léa, Baptiste, Marine Le Pen, Emmanuel Macron et Jordan Bardella, et une seule
commande les entraîne toutes : `scripts/train_video_loras.py`.

- **Les données** : nos vidéos de téléphone, et des interviews YouTube pour les politiques. Un script les découpe en
  extraits de 3,4 s où le visage est assez gros et reconnu, sans changement de plan, recadrés en vertical autour du
  visage. Gemma écrit la légende de chaque extrait.
- **Les pièges des vidéos de téléphone** : elles sont enregistrées couchées, avec une rotation dans les métadonnées. Le
  recadrage tombait à côté du visage, et la planche de contrôle montrait des paysages. On recadre sur l'image telle
  qu'elle s'affiche. Chaque extrait découpé est aussi revérifié : le visage doit être reconnu sur 6 images sur 9.
- **Quand on est deux à l'image**, on garde le visage de la bonne personne, pas le plus grand, et on resserre le
  cadre. Un visage qui ressemble plus à l'autre est écarté.
- **Peu de vidéos de Léa** : 97 vidéos donnent 10 extraits pour elle, 19 pour Baptiste (Léna en avait 26). Une prise
  un peu courte (2,6 s au moins) est ralentie jusqu'à 3,4 s, et les longues prises donnent des extraits qui se
  chevauchent. Le nombre de pas suit le nombre d'extraits (1000 pour Léa, 1500 pour Baptiste), pour ne pas
  apprendre par cœur dix vidéos.
- **Branchée dans l'app** : la LoRA d'un personnage n'était utilisée que par la commande de production des
  épisodes. Les vidéos lancées depuis l'écran des plans (le clip) la prennent maintenant aussi, sur les plans où ce
  personnage est seul, dans un style réaliste. La version de la vidéo le note.
- **Ce que la LoRA ne rattrape pas** : la vidéo part de l'image de départ. Un visage faux sur cette image reste faux.
  La LoRA garde le visage pendant le mouvement ; une bonne image de départ reste la première condition.
