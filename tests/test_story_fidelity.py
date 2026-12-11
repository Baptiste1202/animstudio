from animstudio.pipeline.story import lost_meaning

SCRIPT = ('05s | Plan moyen | Marine entre | "Léna, c\'est l\'enfer ! Le 4 mars 2027 ! '
          'La Cour de cassation me cale ça le 4 mars !"\n'
          '12s | Plan moyen | Léna | "Et alors ?"\n'
          '35s | Plan moyen | Marine | « Pour diriger la France, on n\'a pas besoin d\'être exemplaire ! »')


def test_a_line_cut_down_to_nonsense_is_caught_and_a_faithful_split_is_not():
    # episode 5 (11 Dec 2026): who set the date and half of the punchline were lost in the breakdown
    lost = lost_meaning(SCRIPT, ["Léna, c'est l'enfer !", "Tout est calé le 4 mars !", "Et alors ?",
                                 "C'est n'importe quoi !"])
    assert [m for _, m in lost] == [["2027", "cassation"], ["besoin", "diriger", "exemplaire", "france"]]
    split = ["Léna, c'est l'enfer !", "Le 4 mars 2027 !", "La Cour de cassation me cale ça le 4 mars !",
             "Et alors ?", "Pour diriger la France,", "pas besoin d'être exemplaire !"]
    assert lost_meaning(SCRIPT, split) == []
