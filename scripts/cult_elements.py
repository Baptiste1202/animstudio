"""Cult elements of the series' characters (11 Dec 2026, see docs/NOTES_ECRITURE.md), written into the character
library (each update keeps the previous version in the character's history/). Public facts only; "Jamais : ..."
marks a topic the writer must not use. Edit them afterwards in the app (Personnages > Modifier).

  python scripts/cult_elements.py"""
from animstudio.context import build_context
from animstudio.core.config import load_config

CULT = {
    "emmanuelle-macron-4": [
        "« Poudre de perlinpinpin » (débat face à Marine Le Pen, 2017)",
        "« Je traverse la rue, je vous en trouve » (du travail, à un jeune chômeur, 2018)",
        "« Un pognon de dingue » (les aides sociales, 2018)",
        "« En même temps » : il veut tout et son contraire",
        "« Gaulois réfractaires au changement » (2018) ; « les gens qui ne sont rien » (2017)",
        "« Qu'ils viennent me chercher » (affaire Benalla, 2018)",
        "« Nous sommes en guerre » (Covid, 2020)",
        "Le président « jupitérien », qui décide seul",
        "La dissolution surprise de l'Assemblée (juin 2024)",
        "« Monsieur le Président, pas Manu » (un jeune recadré, 2018) : il déteste qu'on l'appelle Manu",
        "Fin de mandat en mai 2027 : il compte les jours, fait ses cartons, cherche sa reconversion",
        "Brigitte qui le repousse à la porte de l'avion à Hanoï (2025), et « on se chamaillait »",
        "Jamais : les rumeurs sur Brigitte (procès en diffamation)",
        "Jamais : la gifle de 2021 (une violence subie)",
    ],
    "marine-lepen": [
        "Éleveuse de chats : elle parle plus doucement à ses chats qu'à ses alliés",
        "Condamnée en appel le 7 juillet 2026 (assistants parlementaires européens) mais éligible, pourvoi en "
        "cassation : elle en parle comme d'une formalité administrative",
        "En tête des sondages pour 2027 (32 à 34 %) : elle se voit déjà à l'Élysée",
        "Le débat raté face à Macron en 2017 (les fiches mélangées)",
        "La « dédiabolisation » : lisser son image",
        "Son grand rire grave",
        "Le « système », les « mondialistes »",
        "Bardella, son second et son futur Premier ministre",
        "Jamais : la mort de son père (janvier 2025)",
    ],
    "jordan-bardella": [
        "Le roi de TikTok : selfies et vidéos face caméra",
        "Le gendre idéal : costume impeccable, sourire qui ne bouge pas",
        "Son livre « Ce que je cherche » (2024) et ses séances de dédicaces",
        "Il esquive le chiffrage du programme",
        "Matignon « seulement avec une majorité absolue » (2024)",
        "Président du RN et bras droit de Marine Le Pen",
        "Sa compagne, la princesse Maria Carolina de Bourbon-Deux-Siciles (2025) : une Bourbon en 1789, avec légèreté",
        "Jamais : les écrits antisémites qu'on lui attribue et qu'il conteste (affaire en cours)",
        "Jamais : l'agression pendant une dédicace (novembre 2026)",
    ],
    "jean-luc-melenchon": [
        "« La République, c'est moi ! », « Ma personne est sacrée ! » (perquisition, 2018)",
        "Les hologrammes de ses meetings (2017)",
        "Il ne parle pas, il harangue : « camarades ! », et cite Victor Hugo",
        "« Le bruit et la fureur »",
        "« Le problème, c'est celui de ceux qui se gavent » (devenu un remix culte)",
        "La « Nouvelle France » (2026)",
        "Deuxième dans les sondages (16 à 18 %), il se voit au second tour face à Marine Le Pen",
        "La rupture avec le PS",
    ],
    "gabriel-attal": [
        "Le plus jeune Premier ministre de la Ve République (34 ans, 2024)",
        "« Désmicardiser » la France (2024)",
        "« Tu casses, tu répares » (2024)",
        "L'uniforme à l'école (tenue unique) et l'interdiction de l'abaya (2023)",
        "Le « petit Macron » qui veut s'émanciper du patron",
        "Chef de Renaissance, bas dans les sondages pour 2027 (6 à 9 %)",
        "Une réponse et un chiffre pour tout, débit rapide",
    ],
    "bruno-retailleau": [
        "« L'ordre, l'ordre, l'ordre » (2024)",
        "« L'État de droit, ça n'est pas intangible ni sacré » (2024)",
        "Le Vendéen austère : le travail et la discipline avant tout",
        "Ancien ministre de l'Intérieur, président et candidat des Républicains pour 2027 (autour de 7 %)",
    ],
    "raphael-glucksmann": [
        "Fondateur de Place publique, député européen",
        "L'image du bobo parisien intellectuel",
        "Un grand discours moral à chaque question",
        "L'Europe et le soutien à l'Ukraine",
        "Le meilleur score de la gauche face à Marine Le Pen au second tour dans les sondages (44 %, déc. 2026)",
    ],
    "donald-trump": [
        "« Tremendous », « the greatest », « very, very » : tout ce qu'il a est le plus grand de l'histoire",
        "Les droits de douane à tout-va",
        "Il veut acheter le Groenland",
        "Sa salle de bal dorée à la Maison-Blanche (2025)",
        "« Make America Great Again »",
        "Il signe ses décrets au gros feutre noir et les montre à la caméra",
    ],
    "lena": [
        "Se filme en selfie, bras tendu, comme une créatrice de contenu",
        "Pose les questions que tout le monde se pose",
        "A presque toujours le dernier mot",
        "Ses objets : la miche, le pétrin, le tablier enfariné",
    ],
}

PERSONALITY = {
    # The invented title the author refused (10 Dec 2026) removed
    "marine-lepen": ("Duchess of Montretout, head of the house.", "Head of her party and favourite in the polls for 2027."),
}
MACRON = ("President at the end of his reign (his term ends in May 2027), Jupiter-like: sure he is the smartest person "
          "in the room and decides alone. Says « en même temps » and wants everything and its opposite. Explains to the "
          "people what they really think. Hates being called Manu. Already packing his boxes while pretending nothing "
          "will change.")

if __name__ == "__main__":
    lib = build_context(load_config()).library
    for slug, cult in CULT.items():
        changes = {"cult": cult}
        ch = lib.get(slug)
        if slug in PERSONALITY:
            old, new = PERSONALITY[slug]
            changes["personality"] = ch.personality.replace(old, new)
        if slug == "emmanuelle-macron-4" and not ch.personality.strip():
            changes["personality"] = MACRON
        ch = lib.update(slug, changes)
        print(f"{slug}: {len(ch.cult)} éléments, v{ch.version}")
