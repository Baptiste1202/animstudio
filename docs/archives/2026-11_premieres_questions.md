# Archive : premières questions et réponses (novembre 2026)

> **Obsolète.** Ces notes datent du prototype sur services en ligne (RunPod, Seedance, Seedream, Minimax).
> Depuis le 30 nov. 2026, tout tourne en local sur la tour : voir le [journal](../JOURNAL.md). On les garde
> pour l'historique du projet : le choix de l'époque, du style et la règle « parodie, jamais trompeuse ».

Réponses à tes questions

Seedance peut-il générer les images ? Non, c’est un modèle vidéo uniquement. Sur Runpod, il existe en deux versions : Text-to-Video, qui génère des vidéos de 4 à 30 secondes jusqu’en 4K avec audio natif, et Image-to-Video. Pour ton workflow (valider l’image puis l’animer), il te faut l’I2V. Ses paramètres : last_image (image de fin optionnelle), duration de 4 à 30 s, resolution de 480p à 4k, aspect_ratio dont 9:16, et generate_audio (dialogue, effets sonores et musique). 


Les styles (2D illustratif, Arcane…) : ce ne sont pas des paramètres de l’API. La doc Runpod ne mentionne aucun paramètre de style ni d’image de référence. Les plateformes comme rart-digital ajoutent des presets aux prompts. Le style se joue surtout sur l’image de départ, puisque l’I2V garde le style de la première image. Ton sélecteur de style sera donc un fichier de presets (un suffixe pour le prompt image, un autre pour le prompt vidéo). 


Modèle image conseillé : Seedream 4.0. Il est de ByteDance comme Seedance, donc le rendu reste cohérent. Il existe en deux versions sur Runpod, Seedream 4.0 T2I et Seedream 4.0 Edit, à 0,027 $ par image. La version Edit est la plus importante : tu génères d’abord une fiche personnage, puis chaque scène en lui passant cette fiche en référence. C’est ce qui garde tes personnages identiques d’une scène à l’autre. Alternatives possibles : Nano Banana 2 Edit (meilleure qualité, plus cher) ou Qwen Image LoRA si tu veux plus tard entraîner ton propre style. 


Les voix : Seedance 2.5 les génère directement. Il peut produire de la parole synchronisée, des effets sonores et de la musique en même temps que la vidéo, avec synchronisation labiale. Le français fait partie des langues gérées : anglais, chinois, japonais, coréen, espagnol, français, allemand et portugais. Quelques astuces : mettre les dialogues entre guillemets doubles, et préférer un plan rapproché taille avec caméra fixe. Limite connue : rien ne garantit qu’un personnage garde exactement la même voix d’un clip à l’autre. Si ça te gêne, on peut passer plus tard en mode TTS : Runpod propose Chatterbox Turbo et Minimax Speech 02 HD, et InfiniteTalk pour le lip-sync. 


La musique : oui, tu peux l’héberger sur Runpod. Les endpoints publics de Runpod n’ont aucun modèle musical, il faut donc déployer ton propre endpoint serverless. Je te conseille ACE-Step 1.5 : il est open source (licence MIT) et tourne sur Runpod serverless, et il génère de 5 à 240 secondes par appel, assez pour couvrir tout un film. Pourquoi une piste unique : si chaque clip Seedance génère sa propre musique, elle change à chaque coupe. Il vaut mieux demander à Seedance « dialogues + effets sonores, sans musique », puis mixer une seule piste ACE-Step sur l’ensemble avec ffmpeg. 


Ordre de grandeur des coûts : 480p à 0,18 $/s, 720p à 0,36 $/s, 1080p à 0,90 $/s. Une minute coûte donc environ 11 $ en 480p, 22 $ en 720p et 54 $ en 1080p, plus quelques centimes d’images. D’où l’intérêt d’un mode brouillon en 480p. 
runpod

Vidéos politiques parodiques : sur TikTok, il faut étiqueter les médias synthétiques, et un deepfake de personnalité publique est interdit s’il laisse croire à un soutien politique. Même avec l’étiquette, TikTok interdit les contenus qui montrent faussement des personnalités publiques dans certains contextes. Ma recommandation : un style caricatural assumé, jamais photoréaliste, et une étiquette « Parodie – IA » ajoutée automatiquement. En France, l’article 226-8 du Code pénal s’applique aussi aux montages faits par IA. Je ne suis pas juriste, vérifie ce point si tu publies régulièrement. Il est aussi possible que les filtres de ByteDance refusent les visages de vraies personnes. 
Substack
tiktok


Les lèvres : InfiniteTalk, c'est justement la synchronisation
Trois outils différents :

Wan 2.2 : image + texte → vidéo muette. Si tu écris « il parle », la bouche bouge, mais au hasard, sans aucun son à suivre.
Seedance 1.5 Pro avec audio : image + texte → vidéo et son. Il invente une voix et synchronise lui-même les lèvres dessus.
InfiniteTalk : image ou vidéo + un fichier de voix → la bouche, le visage et la tête suivent les syllabes. C'est l'outil de synchronisation labiale, et il existe en deux modes :
à partir d'une image (l'endpoint public) : il fabrique lui-même le plan parlant. C'est ce que je décrivais dans mon premier message. Les lèvres sont bien synchronisées, mais le mouvement vient d'InfiniteTalk (tête, expressions, petits gestes), pas de l'action décrite pour Wan.
doublage (le worker du Hub) : il prend le clip Wan ou Seedance déjà généré et refait la bouche pour coller à la voix. L'action est gardée et les lèvres sont synchronisées.
Le son avec Wan et avec Seedance
Wan 2.2 (ton endpoint)	Seedance 1.5 Pro
Son produit	aucun	voix + bruitages générés avec la vidéo
Même voix d'un clip à l'autre	oui, avec une voix de synthèse fixe	non : il réinvente la voix à chaque clip. On peut la décrire dans le prompt, sans garantie
Texte prononcé	exact (voix de synthèse)	il peut le modifier ; le français reste à tester
Durée d'un clip	environ 5 s, clips enchaînés	4 à 12 s
Coût pour 5 s en 480p	environ 0,03–0,05 $ une fois le worker démarré	0,12 $
Pérennité	ton endpoint, sous ton contrôle	annoncé comme bientôt retiré, sans date
Trois façons de faire parler un personnage
Méthode	Même voix	Lèvres synchronisées	Action pendant la réplique	Coût d'un plan de 5 s en 480p
1. Seedance avec son audio	❌	✅	✅	0,12 $
2. Voix de synthèse + InfiniteTalk à partir de l'image (public)	✅	✅	limitée	~0,26 $
3. Voix de synthèse + clip Wan ou Seedance + doublage InfiniteTalk (Hub)	✅	✅	✅	clip + temps GPU du doublage (à mesurer)
Pour ton objectif (une voix constante, cohérente avec l'image), seules les méthodes 2 et 3 conviennent. Je propose donc :

La voix vient toujours d'une voix de synthèse fixe, notée dans character.json (Minimax Speech 02 HD).
Les lèvres sont toujours faites par InfiniteTalk, quel que soit le modèle vidéo de la scène. Seedance tourne donc sans son audio.
Wan et Seedance sont ainsi doublés de la même manière, ce qui rend la comparaison de coût et de qualité équitable.
Un seul personnage parle par plan, en alternant les plans (champ / contrechamp). Les dernières versions du worker ont retiré le mode à deux personnes.
Ce qui change dans le plan
Le son se limite aux voix. Il n'y a plus d'ACE-Step, de MMAudio, de ducking ni d'audio importé.
Le montage enchaîne les clips, ajoute les voix, normalise à −14 LUFS et incruste les sous-titres. Ceux-ci tombent pile, puisqu'on connaît la durée exacte de chaque réplique.
Prototype, toujours sous 2 $ : Claude ~0,20 $ + images 0,11 $ + Seedance 5 s 0,12 $ + Wan ~0,05–0,25 $ + voix ~0,01 $ + doublages et un plan InfiniteTalk public ~0,25 $ + démarrages à froid. Total : environ 1,0 à 1,5 $.
Avant de lancer P0
Plans parlants du prototype : je teste les méthodes 2 et 3 sur la même réplique pour que tu compares (c'est ce que je recommande), ou une seule des deux ?
Endpoint InfiniteTalk depuis le Hub : tu me donnes le feu vert pour le créer ? Il aurait min 0, max 1 et 2 s d'inactivité. Rien n'est facturé tant qu'aucun job n'arrive, puis le chargement du modèle l'est à chaque démarrage à froid. Je te donnerai le prix horaire lu dans le catalogue avant de le créer.
Wan 2.2 public comme troisième choix : oui ou non ?
Dès ta réponse, je lance P0, qui ne fait aucun appel payant.


idée se serie : 
personne fictif qui vit une autre époque, son actu est la notre : Roi macron etc
    elle peut etre chevaliere
    paysane
    quelle époque moyen age, renaissance, antiquité ? 

POV une boulangère lors de la révolution francaise. héroine du peuple
Sinon juste montrer les personnages. Il faut tester POV et comèdie 

Époque	Avantages	Limites
Fin XVIIIe, Versailles avant 1789	La correspondance avec la politique française est parfaite : roi et cour (ministres), impôts, pain cher (inflation), peuple qui gronde (gilets jaunes, manifestations). Tout le monde comprend en une seconde.	Moins de place pour l’aventure et l’action.
Moyen Âge	Le plus populaire et le plus souple : chevaliers, seigneurs, taxes, corvées. Lien direct avec Kaamelott. Va bien avec ta chevalière et l’aventure.	La satire est moins précise : il n’y a pas de « gouvernement ».
XIXe, révolution industrielle	Le parallèle « train = IA » et le mal du siècle est très intelligent.	Plus intellectuel et moins comique au premier coup d’œil, avec une esthétique moins reconnaissable. Bon sujet pour un épisode, pas pour toute une chaîne.

style cartoon:
reconnaissable
pas forcèment associé à l'IA

par exemple : arcane / révolution francaise




Un LoRA de style, plus tard, quand tu auras environ 30 bonnes images (après 3 à 5 épisodes). C'est un petit modèle complémentaire, entraîné une fois pour quelques dollars, qui dessine dans ton style sans références. Il faudra alors une génération d'images ouverte, par exemple Qwen Image LoRA sur Runpod (0,025 $ par image), car Seedream n'en accepte pas.


Une variante satirique pour la Galerie des Glaces

Dans l’esprit Arcane, où l’on voit toujours l’autre monde, tu peux ajouter cette ligne dans « Changes ». Elle te donne un plan parfait pour un épisode sur les inégalités :

- In one single mirror at the far right, instead of the gallery, the reflection shows a dark smoky Paris slum alley, as if the mirror revealed what the court refuses to see.