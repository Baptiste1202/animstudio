# Vidéos de référence : ce qu'elles font bien (10 déc. 2026)

Trois vidéos virales choisies par l'auteur, enregistrées à l'écran dans `output/idee_scénario/`. Il y a une
planche avec une image par plan à côté de chacune. Les enregistrements n'ont pas de son : l'analyse porte
sur l'image, les textes à l'écran et le montage.

| Vidéo | Sujet | Durée | Plans | Plan moyen |
|---|---|---|---|---|
| **19h55** ⭐ | Macron s'enfuit de l'Élysée avec le coffre « ARGENT DU PEUPLE » pendant que les agriculteurs manifestent (signée RART) | 70 s | 43 | 1,6 s |
| **19h57** ⭐ | Clash de rap en costumes du XVIIIe : Macron roi, Teddy Riner, Mélenchon, plateau de franceinfo (signée RART) | 86 s | 41 | 1,9 s |
| 19h49 | Récit des émeutes en style anime, voix off, puis un héros inattendu (format horizontal) | 103 s | 55 | 1,9 s |

Nos épisodes ont des plans de 4 à 8 s.

## Ce qu'on retient

1. **Un plan toutes les 1,5 à 2 s.** Chaque plan porte une réplique courte ou une action. Pour nous, c'est
   aussi une solution technique : un plan de 2 s laisse moins de temps au visage pour dériver et à la
   caméra pour partir trop loin (les défauts de l'épisode 4). Et il se génère plus vite.
2. **Un ou deux personnages à l'image, rarement plus.** Même le rap à six personnages donne un couplet, donc
   un plan, à chacun. Cela permet une LoRA par personnage sans les mélanger dans le même plan.
3. **Beaucoup de plans d'insert sans visage** : environ un tiers de la vidéo de 19h55 (le coffre, la montre,
   les pieds sur la corniche, la corde de rideaux, la main qui tire). Ils racontent l'action, sont faciles
   pour le modèle vidéo et ne posent aucun problème d'identité.
4. **Le contexte en 2 s** : un carton « PALAIS DE L'ÉLYSÉE, PARIS, 2025 » sur une image d'actualité (les
   tracteurs). On sait tout de suite de quoi on parle.
5. **Un accessoire-symbole avec un texte lisible** porte la satire : le coffre « ARGENT DU PEUPLE ». Un
   **gag récurrent** fait de même : l'affiche « ENCORE MOI ! » de Mélenchon revient trois fois et finit
   par se décoller.
6. **Une escalade absurde, puis une chute en jeu de mots sur le vocabulaire politique.** Dans la vidéo de
   19h55 : la fenêtre, les rideaux Louis XV, le drone, le tas de fumier et « RENAISSANCE !!! ». Même les
   cartons sont des blagues : « 49,3 minutes plus tard… ».
7. **Des répliques de 3 à 6 mots**, souvent des exclamations, avec des sous-titres bilingues français et
   anglais.
8. **La caricature passe par le jeu et l'objectif, pas par le dessin.** Le rendu est réaliste, mais les
   visages sont filmés très près au grand-angle, en contre-plongée, avec des grimaces et des bouches grandes
   ouvertes.
9. **Une fin qui ouvre la suite** : le rap revient au trône du début, la fuite finit sur « À suivre… ». Le
   « abonnez-vous maintenant ! » est dit par un personnage, dans l'histoire. Une signature revient à la fin
   de chaque vidéo (« Directed by RART », logo en filigrane).
10. **L'anachronisme inversé** (vidéo de 19h57) : des costumes du XVIIIe dans des lieux d'aujourd'hui (un
    gymnase, un studio de radio). C'est le miroir de notre idée, Léna en 1789 qui se filme en selfie.

## À essayer chez nous

- Des plans de 2 à 3 s dans le découpage, avec une réplique de 4 à 7 mots par plan.
- Des plans d'insert prévus dès le découpage (objets, mains, pieds) entre les plans de visage.
- Un carton de lieu et de date dans l'accroche.
- Un accessoire-symbole par épisode et un gag récurrent.
- Une signature de fin pour la série.
- **Plus tard** (décision de l'auteur, 10 déc.) : un épisode entièrement en rap.

Rien de tout cela n'est encore dans `modes/dessin_anime.yaml`.
