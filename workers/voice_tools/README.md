# Worker `voice_tools` : une voix fixe par personnage (variante D)

**À quoi il sert.** Seedance génère la voix, les bruitages et les lèvres en même temps, mais rien ne garantit
que la voix d'un personnage reste la même d'un clip à l'autre. Ce worker :

1. sépare la voix du reste du son (Demucs, modèle `htdemucs`) ;
2. transforme la voix vers la **voix de référence** du personnage (Chatterbox VC, licence MIT), sans changer
   le rythme : les lèvres restent synchronisées ;
3. remixe la voix transformée avec les bruitages d'origine.

Entrée / sortie : voir l'en-tête de [handler.py](handler.py).
Dans AnimStudio : fournisseur `voice_conversion / chatterbox_vc` dans `config.yaml`.

## 1. Tester sur ton PC (gratuit, sans GPU)

Docker Desktop doit être lancé.

```powershell
cd C:\Users\bateb\source\repos\IA_farm_bot_anime\workers\voice_tools
docker build -t animstudio-voice-tools:dev .          # 15 à 30 min la première fois, image d'environ 10 Go
docker run --rm `
  -v C:\Users\bateb\source\repos\IA_farm_bot_anime\output\banc-essai-meme-voix:/data `
  -v ${PWD}:/test animstudio-voice-tools:dev `
  python /test/local_test.py /data/clip_2.mp4 /data/voix_1.mp3 /data/clip_2_converti
```

Résultat : `clip_2_converti_mix.wav` (la réplique 2 avec la voix de la réplique 1) et `clip_2_converti_voice.wav`.

## 2. Déployer sur RunPod Serverless (via GitHub, rien à envoyer depuis ton PC)

RunPod sait construire l'image lui-même à partir d'un dépôt GitHub : pas besoin de pousser 10 Go depuis
ta connexion.

1. **Dépôt GitHub** : pousse ce projet (ou seulement le dossier `workers/voice_tools`) dans un dépôt,
   privé de préférence.
2. **Relier GitHub à RunPod** : console.runpod.io → *Settings* → *Connections* → *GitHub* → autoriser le dépôt.
3. **Créer l'endpoint** : *Serverless* → *New Endpoint* → *GitHub Repo* → choisir le dépôt et la branche.
   - *Dockerfile path* : `workers/voice_tools/Dockerfile` ; *Build context* : `workers/voice_tools`.
   - **GPU** : 24 Go suffisent largement (Chatterbox VC et Demucs tiennent dans moins de 8 Go).
     Choisir le pool **AMPERE_24** (L4, RTX A5000, RTX 3090) : **0,75 $/h** en serverless (catalogue lu le
     15 nov. 2026), le moins cher qui a du stock. Une 4090 (ADA_24, 1,34 $/h) irait plus vite mais coûte presque
     le double pour un travail de quelques secondes.
   - **Workers : min 0, max 1.** **Idle timeout : 2 s** (règle du projet : rien ne tourne pour rien).
   - **FlashBoot** activé. **Execution timeout** : 600 s.
   - Aucun volume réseau : les poids sont dans l'image.
4. La première construction prend 15 à 30 min (onglet *Builds*). Rien n'est facturé pendant la construction.
5. Copier l'**ID de l'endpoint** dans `config.yaml` → `providers.voice_conversion.chatterbox_vc.endpoint_id`.

## 3. Ce que ça coûte

- **Au repos : 0 $** (0 worker minimum).
- **Démarrage à froid** : le worker charge les modèles (environ 20 à 40 s, facturés), puis traite le clip.
- **Par clip de 5 s** : de l'ordre de 10 à 20 s de GPU, soit **0,002 à 0,004 $** sur AMPERE_24, plus le
  démarrage à froid s'il était éteint (environ 0,01 $). À mesurer au premier vrai job : AnimStudio note
  `executionTime` et `delayTime` de chaque job dans la page Coûts.
- AnimStudio envoie les clips d'un même lot à la suite pour ne payer qu'un démarrage à froid.

## 4. Mettre à jour

Pousser sur la branche suivie : RunPod reconstruit et déploie la nouvelle version (onglet *Releases*).
Les jobs en cours finissent sur l'ancienne version.

## Limites connues

- La séparation est moins propre quand un bruit fort couvre la voix (cris de foule, musique).
- Chatterbox VC copie le timbre de la référence, pas l'accent : la référence doit être une voix française
  propre de 5 à 20 s (par exemple la meilleure réplique Seedance du personnage).
- L'audio produit contient le filigrane inaudible « Perth » de Resemble AI (prévu par Chatterbox).
