from animstudio.pipeline.music import (Song, SongLine, SongSection, ace_lyrics, end_cut, scenario_lines, seconds,
                                      song_problems, start_cut)

LINES = [{"char": "marine-lepen", "text": "Le sacrifice est le prix de la victoire !"},
         {"char": "lena", "text": "C'est quoi ce délire ? Tu t'es évadée d'où ?"}]


def _song(*sections):
    return Song(title="t", tags="metal, female vocals", bpm=129, sections=list(sections))


def test_a_song_sings_every_line_word_for_word_and_in_order():
    ok = _song(SongSection(kind="intro", bars=1, picture="le boulet s'écrase sur les pavés"),
               SongSection(kind="couplet", bars=16, lines=[SongLine(singer="marine-lepen", text="Le sacrifice est le prix"),
                                                           SongLine(singer="marine-lepen", text="de la victoire !")]),
               SongSection(kind="refrain", bars=16, lines=[SongLine(singer="lena", text="C'est quoi ce délire ?"),
                                                           SongLine(singer="lena", text="Tu t'es évadée d'où ?")]),
               SongSection(kind="refrain", bars=4, lines=[SongLine(singer="lena", text="C'est quoi ce délire ?")]))
    assert song_problems(ok, LINES) == []
    changed = _song(SongSection(kind="couplet", bars=30, lines=[
        SongLine(singer="marine-lepen", text="Le sacrifice c'est le prix de la victoire !"),
        SongLine(singer="lena", text="C'est quoi ce délire ? Tu t'es évadée d'où ?"),
        SongLine(singer="lena", text="Et en plus je chante !")]))
    problems = song_problems(changed, LINES)
    assert any("Le sacrifice est le prix" in p for p in problems)
    assert any("et en plus je chante" in p for p in problems)


def test_an_instrumental_section_shows_a_gag_and_the_length_is_checked():
    song = _song(SongSection(kind="solo", bars=4), SongSection(kind="couplet", bars=2, lines=[
        SongLine(singer="marine-lepen", text=LINES[0]["text"]), SongLine(singer="lena", text=LINES[1]["text"])]))
    problems = song_problems(song, LINES)
    assert any("sans gag" in p for p in problems) and any("durée" in p for p in problems)
    assert round(seconds(song), 1) == 11.2
    assert ace_lyrics(song, {}).startswith("[Guitar Solo]\n[Instrumental]\n\n[Verse]\nLe sacrifice")


def test_the_lines_of_a_news_scenario_are_read_with_their_speaker():
    script = ('00:00 | Gros plan | Un boulet s\'écrase. | MARINE : "Le sacrifice est le prix de la victoire !"\n'
              '00:15 | Plan moyen | Léna regarde. | LÉNA : "C\'est quoi ce délire ? Tu t\'es évadée d\'où ?"\n'
              '00:20 | Plan large | La rue. | (pas de réplique)')
    lines = scenario_lines(script, {"Marine": "marine-lepen", "Léna": "lena"})
    assert [(x["char"], x["text"]) for x in lines] == [(x["char"], x["text"]) for x in LINES]
    assert lines[0]["action"] == "Un boulet s'écrase."


def test_a_version_is_scored_on_the_lines_whisper_hears():
    from animstudio.pipeline.music import lyrics_heard
    song = _song(SongSection(kind="couplet", bars=8, lines=[
        SongLine(singer="marine-lepen", text="Le système croit m'enchaîner,"),
        SongLine(singer="marine-lepen", text="mais ce n'est qu'un détail administratif."),
        SongLine(singer="lena", text="Ouais, combat contre la gravité, surtout.")]))
    heard = "Le système promenchené Mais ce n'est qu'un détail administratif C'est un boulet aux pieds"
    share, missing = lyrics_heard(song, heard)
    assert missing == ["Le système croit m'enchaîner,", "Ouais, combat contre la gravité, surtout."]
    assert 0.3 < share < 0.6


def test_the_voice_comes_in_within_the_first_seconds():
    # the author, 16 Dec 2026: the lines must come in within 2-3 s to hold the viewer
    verse = SongSection(kind="couplet", bars=26, lines=[SongLine(singer="marine-lepen", text=LINES[0]["text"]),
                                                        SongLine(singer="lena", text=LINES[1]["text"])])
    assert song_problems(_song(SongSection(kind="intro", bars=1, picture="le boulet"), verse), LINES) == []
    late = song_problems(_song(SongSection(kind="intro", bars=4, picture="le boulet"), verse), LINES)
    assert any("avant la première réplique" in p for p in late)
    # ACE-Step adds an intro of its own: the version is cut one bar (1.86 s at 129 BPM) before the first word,
    # and after the last one plus the instrumental sections written after it and one bar to ring out
    assert start_cut(8.02, 129) == 6.16 and start_cut(1.0, 129) == 0.0 and start_cut(None, 129) == 0.0
    song = _song(verse, SongSection(kind="break", bars=2, picture="le boulet roule"))
    assert end_cut(70.0, song, 95.0) == round(70.0 + 3 * 240 / 129, 3) and end_cut(94.0, song, 95.0) == 95.0
    assert end_cut(None, song, 95.0) == 95.0
