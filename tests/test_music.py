from tests.conftest import needs_ffmpeg
from animstudio.pipeline.music import (Song, SongLine, SongSection, ace_lyrics, end_cut, scenario_lines, seconds,
                                      song_problems, start_cut)

LINES = [{"char": "marine-lepen", "text": "Le sacrifice est le prix de la victoire !"},
         {"char": "lena", "text": "C'est quoi ce délire ? Tu t'es évadée d'où ?"}]


def _song(*sections):
    return Song(title="t", tags="metal, female vocals", bpm=129, sections=list(sections))


def test_a_song_sings_every_line_word_for_word_and_in_order():
    ok = _song(SongSection(kind="intro", bars=1, picture="le boulet s'écrase sur les pavés"),
               SongSection(kind="couplet", bars=4, lines=[SongLine(singer="marine-lepen", text="Le sacrifice est le prix"),
                                                           SongLine(singer="marine-lepen", text="de la victoire !")]),
               SongSection(kind="refrain", bars=4, lines=[SongLine(singer="lena", text="C'est quoi ce délire ?"),
                                                           SongLine(singer="lena", text="Tu t'es évadée d'où ?")]),
               SongSection(kind="refrain", bars=2, lines=[SongLine(singer="lena", text="C'est quoi ce délire ?")]))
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


def test_the_cut_starts_on_the_first_line_of_the_lyrics_not_on_a_shout():
    # version 4, 16 Dec 2026: Whisper heard "Ouah ça !" at 0 s in the band's intro, and the voice came in at 9 s
    from animstudio.pipeline.music import sung_span
    song = _song(SongSection(kind="couplet", bars=26, lines=[SongLine(singer="marine-lepen", text=LINES[0]["text"]),
                                                             SongLine(singer="lena", text=LINES[1]["text"])]))
    words = [["Ouah", 0.0, 0.3], ["ça", 0.3, 0.6]]
    sung = [w for w in LINES[0]["text"].split() + LINES[1]["text"].split() if w not in "!?"]
    words += [[w, 9 + i * 0.4, 9.3 + i * 0.4] for i, w in enumerate(sung)]
    first, last, placed = sung_span(song, words)
    assert first == 9.0 and [x["singer"] for x in placed] == ["marine-lepen", "lena"] and last == words[-1][2]


def test_the_lyrics_follow_the_pseudo_script(tmp_path):
    # Le Boulet, 16 Dec 2026: the author edited the pseudo-script after the lyrics were written, version 4 sang the
    # old lines; the next composition writes the lyrics again
    import json
    from types import SimpleNamespace
    from animstudio.production import song as song_run
    lines = [{"char": "marine-lepen", "text": "C'est ça, le prix du sacrifice !"}]
    c = SimpleNamespace(storage=SimpleNamespace(path=lambda key: tmp_path / key))
    out = song_run.folder(c, "p")
    out.mkdir(parents=True)
    assert not song_run.lyrics_stale(c, "p", lines)                     # no lyrics yet: nothing out of date
    (out / "chanson.json").write_text("{}")
    assert song_run.lyrics_stale(c, "p", lines)                         # lyrics of unknown lines
    (out / "chanson_source.json").write_text(json.dumps({"lines_key": song_run.lines_key(lines)}))
    assert not song_run.lyrics_stale(c, "p", lines)
    assert song_run.lyrics_stale(c, "p", [{**lines[0], "text": "On dirait plutôt que t'as le seum."}])


def test_a_sung_section_gets_two_bars_per_line_and_a_song_lasts_a_minute_at_most():
    # 16 Dec 2026: 7 lines in 7 bars, ACE-Step swallowed a third of them; 17 Dec: a minute at most (author)
    from animstudio.pipeline.music import fit_bars
    lines = [SongLine(singer="lena", text=f"Ligne numéro {i} du couplet") for i in range(7)]
    song = _song(SongSection(kind="couplet", bars=7, lines=lines), *[
        SongSection(kind="couplet", bars=2, lines=[SongLine(singer="lena", text="Encore une ligne")]) for _ in range(30)])
    problems = song_problems(song, [])
    assert song.sections[0].bars == 7          # the check does not change the song it reads
    assert fit_bars(song).sections[0].bars == 14 and seconds(song) > 90
    assert any("une minute au plus" in p for p in problems)


def test_lines_left_out_of_a_full_minute_are_fine_but_not_when_there_is_room():
    script = [{"char": "lena", "text": f"Réplique numéro {i} de Léna"} for i in range(20)]
    full = _song(*[SongSection(kind="couplet", bars=2, lines=[SongLine(singer="lena", text=x["text"])])
                   for x in script[:16]])                     # 16 lines x 2 bars at 129 BPM = 59.5 s
    assert not any("absente" in p for p in song_problems(full, script))
    short = _song(*[SongSection(kind="couplet", bars=2, lines=[SongLine(singer="lena", text=x["text"])])
                    for x in script[:6]])
    assert sum("absente" in p for p in song_problems(short, script)) == 14


def test_the_author_rates_versions_voices_and_trials_from_0_to_5_stars(client, context):
    import json as _json
    pid = client.post("/api/projects", json={"title": "Chanson"}).json()["id"]
    root = context.storage.path(f"projects/{pid}/musique")
    (root / "essais").mkdir(parents=True)
    (root / "proposition_1.json").write_text(_json.dumps({"lyrics": "x"}))
    (root / "proposition_1.flac").write_bytes(b"a")
    for f in ("proposition_1_rvc.flac", "heartmula_s1.flac"):
        (root / "essais" / f).write_bytes(b"a")
    (root / "essais" / "heartmula_s1.json").write_text(_json.dumps({"model": "heartmula"}))
    url = f"/api/projects/{pid}/music/ratings"

    client.put(url, json={"name": "proposition_1.flac", "stars": 4})
    client.put(url, json={"name": "proposition_1_rvc.flac", "stars": 0})
    r = client.put(url, json={"name": "heartmula_s1.flac", "stars": 5}).json()
    assert r["ratings"] == {"proposition_1.flac": 4, "proposition_1_rvc.flac": 0, "heartmula_s1.flac": 5}
    assert client.put(url, json={"name": "heartmula_s1.flac", "stars": None}).json()["ratings"] == \
        {"proposition_1.flac": 4, "proposition_1_rvc.flac": 0}
    assert client.put(url, json={"name": "heartmula_s1.flac", "stars": 6}).status_code == 400
    assert client.put(url, json={"name": "../chanson.json", "stars": 3}).status_code == 400


@needs_ffmpeg
def test_a_composers_trial_becomes_a_version_and_the_episodes_song(client, context, monkeypatch):
    import json as _json
    import subprocess
    from animstudio.pipeline import clip_check, music
    pid = client.post("/api/projects", json={"title": "Chanson", "mode": "musique"}).json()["id"]
    root = context.storage.path(f"projects/{pid}/musique")
    (root / "essais").mkdir(parents=True)
    song = _song(SongSection(kind="couplet", bars=4, lines=[SongLine(singer="lena", text="Ton pain est à moi")]))
    (root / "chanson.json").write_text(song.model_dump_json())
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=12",
                    str(root / "essais" / "heartmula_rl_s1_brut.mp3")], check=True)
    (root / "essais" / "heartmula_rl_s1.flac").write_bytes(b"a")
    (root / "essais" / "heartmula_rl_s1.json").write_text(_json.dumps(
        {"model": "heartmula_rl", "seed": 1, "lyrics": music.ace_lyrics(music.fit_bars(song), {})}))
    words = [["Ton", 1.0, 1.4], ["pain", 1.4, 1.8], ["est", 1.8, 2.0], ["à", 2.0, 2.1], ["moi", 2.1, 2.6]]
    monkeypatch.setattr(clip_check, "transcribe_words", lambda wavs: [{"text": "Ton pain est à moi", "words": words,
                                                                        "first": 1.0, "last": 2.6}])
    r = client.post(f"/api/projects/{pid}/music/adopt", json={"name": "heartmula_rl_s1.flac"}).json()
    assert r["chosen"] == "proposition_1.flac"
    v = r["proposals"][0]
    assert v["model"] == "heartmula_rl" and v["lines"][0]["text"] == "Ton pain est à moi" and v["song"]
    assert r["trials"][0]["adopted"] == "proposition_1.flac"
    again = client.post(f"/api/projects/{pid}/music/adopt", json={"name": "heartmula_rl_s1.flac"}).json()
    assert len(again["proposals"]) == 1                   # chosen twice: still one version


def test_the_lyrics_are_written_apart_and_composing_never_rewrites_them(client, context, monkeypatch):
    """Step Chanson: 1. the lyricist writes the lyrics (their own button), 2. the composers sing them as they are;
    composing without lyrics, or on lyrics older than the pseudo-script, is refused instead of rewriting them."""
    import json as _json
    from animstudio.api import music as music_api
    from animstudio.production import song as song_mod
    pid = client.post("/api/projects", json={"title": "Chanson", "mode": "musique"}).json()["id"]
    ref = context.storage.root / music_api.music.SONGS / "ref"
    ref.mkdir(parents=True)
    (ref / "musique.json").write_text("{}")
    context.cfg.mock = False                    # the songs use the tower's models: nothing is started here
    started = []

    class Process:
        pid = 4242

        def __init__(self, cmd, **kw):
            started.append(cmd)

    monkeypatch.setattr(music_api.subprocess, "Popen", Process)
    monkeypatch.setattr(music_api, "_alive", lambda pid: False)
    url = f"/api/projects/{pid}/music"
    r = client.post(url, json={"reference": "ref", "n": 2, "models": ["heartmula_rl"]})
    assert r.status_code == 400 and "paroles" in r.json()["detail"] and not started

    r = client.post(f"{url}/lyrics", json={"reference": "ref"})
    assert r.status_code == 200, r.text
    assert started[-1][-3:] == ["--n", "0", "--rewrite"]
    assert _json.loads((song_mod.folder(context, pid) / "statut.json").read_text())["task"] == "lyrics"

    root = song_mod.folder(context, pid)
    (root / "chanson.json").write_text("{}")
    monkeypatch.setattr(song_mod, "lyrics_stale", lambda c, p, lines=None: True)
    r = client.post(url, json={"reference": "ref", "n": 2, "models": ["heartmula_rl"]})
    assert r.status_code == 400 and "réécris" in r.json()["detail"] and len(started) == 1

    monkeypatch.setattr(song_mod, "lyrics_stale", lambda c, p, lines=None: False)
    r = client.post(url, json={"reference": "ref", "n": 2, "models": ["heartmula_rl"]})
    assert r.status_code == 200, r.text
    assert "--rewrite" not in started[-1] and started[-1][-4:] == ["--n", "2", "--composers", "heartmula_rl"]
    assert _json.loads((root / "statut.json").read_text())["task"] == "compose"


def test_a_song_the_author_likes_starts_a_new_project(client, context):
    """A version (or a bench trial) becomes the chosen song of a new project with this one's story, no shots."""
    import json as _json
    pid = client.post("/api/projects", json={"title": "Chanson", "mode": "musique", "script": "LÉNA : Mon pain."}).json()["id"]
    root = context.storage.path(f"projects/{pid}/musique")
    root.mkdir(parents=True)
    song = _song(SongSection(kind="couplet", bars=4, lines=[SongLine(singer="lena", text="Mon pain")], picture="Léna pétrit"))
    (root / "chanson.json").write_text(song.model_dump_json())
    (root / "proposition_3.flac").write_bytes(b"flac")
    (root / "proposition_3.json").write_text(_json.dumps({"n": 3, "model": "heartmula_rl", "seconds": 12,
                                                          "song": song.model_dump(), "lines": []}))
    (root / "notes.json").write_text(_json.dumps({"proposition_3.flac": 5}))
    r = client.post(f"/api/projects/{pid}/music/new-project", json={"name": "proposition_3.flac"})
    assert r.status_code == 200, r.text
    new = client.get(f"/api/projects/{r.json()['id']}").json()
    assert new["title"] == "Chanson · version 3" and new["mode"] == "musique" and new["script"] == "LÉNA : Mon pain."
    assert new["music_chosen"] == "proposition_1.flac" and new["scenes"] == []
    m = client.get(f"/api/projects/{new['id']}/music").json()
    assert m["song"]["sections"][0]["picture"] == "Léna pétrit" and not m["lyrics_stale"]
    assert [v["name"] for v in m["proposals"]] == ["proposition_1.flac"] and m["ratings"] == {"proposition_1.flac": 5}
    assert client.post(f"/api/projects/{pid}/music/new-project", json={"name": "../x.flac"}).status_code == 400


def test_the_authors_shot_list_timed_on_the_song_replaces_the_lyricists_pictures():
    from animstudio.pipeline.listen import author_directions, describe, direct
    script = """  0 - 0:13
 marine sur scène, assise sur un tabouret haut
 gros plan sur son visage

 0:13-0:19
 plan elargis, elle se leve

 0:31 - 0:43
 marine danse avec le public
 on voit les musiciens
 1:06
 bardella entre dans le champ"""
    d = author_directions(script)
    assert [(x["start"], x["end"]) for x in d] == [(0, 13), (13, 19), (31, 43), (66, 10_000.0)]
    assert d[0]["text"] == "marine sur scène, assise sur un tabouret haut ; gros plan sur son visage"
    d = d[1:]
    assert d[1]["text"] == "marine danse avec le public ; on voit les musiciens"
    assert author_directions("LÉNA : Mon pain.\n(elle pétrit)") == []
    base = dict(sung=True, singer="lena", text="x", kind="couplet", part="", energy="fort", rise="", burst=False,
                picture="le parolier")
    moments = direct([{**base, "start": 12.0, "end": 18.0, "duration": 6.0}, {**base, "start": 20.0, "end": 30.0, "duration": 10.0},
                      {**base, "start": 40.0, "end": 47.0, "duration": 7.0}], d)
    assert [m["direction"] for m in moments] == ["plan elargis, elle se leve", "",
                                                 "marine danse avec le public ; on voit les musiciens"]
    text = describe(moments, {"lena": "Léna"})
    assert "indication de l'auteur : plan elargis" in text and text.count("image prévue : le parolier") == 1
    # the last direction, without an end, lasts while the singing stays as it was: the solo, not the lines after
    solo = {**base, "sung": False}
    tail = direct([{**solo, "start": 64.0, "end": 70.0, "duration": 6.0}, {**solo, "start": 70.0, "end": 80.0, "duration": 10.0},
                   {**base, "start": 80.0, "end": 84.0, "duration": 4.0}], d)
    assert [m["direction"] for m in tail] == ["bardella entre dans le champ"] * 2 + [""]


def test_a_change_of_singer_is_placed_on_the_words_heard_around_it():
    """Le Boulet, 17 Dec 2026: Whisper on the whole song placed Léna's lines 0.6 s off; heard alone, the five
    seconds around each change of singer give the real cut (words as transcribed then)."""
    from animstudio.pipeline import listen
    lines = [{"i": 3, "singer": "Gang", "text": "C'est ça, le prix du sacrifice !", "start": 8.82, "end": 10.64},
             {"i": 4, "singer": "Léna", "text": "C'est quoi ce truc, Marine ?", "start": 11.72, "end": 13.1},
             {"i": 24, "singer": "Léna", "text": "On dirait plutôt que t'as le seum.", "start": 88.94, "end": 89.96},
             {"i": 25, "singer": "Marine Lepen", "text": "Alors, on continue le sacrifice ?", "start": 89.96, "end": 94.16}]
    spans = listen.turn_spans(lines)
    assert [round(a, 2) for a, _ in spans] == [9.22, 87.46]          # Gang -> Léna, Léna -> Marine (not Léna -> Léna)
    off = 8.5
    heard_4 = [[w, s + off, e + off] for w, s, e in [["sacrifice", 1.16, 2.1], ["C", 2.64, 3.08], ["'est", 3.08, 3.24],
                                                     ["quoi", 3.24, 3.5], ["ce", 3.5, 3.74]]]
    off = 86.5
    heard_33 = [[w, s + off, e + off] for w, s, e in [["On", 2.44, 2.72], ["le", 3.64, 3.86], ["seum", 3.86, 4.08],
                                                      ["Alors", 5.16, 5.6], ["on...", 5.6, 5.98]]]
    out = listen.refine_turns(lines, [heard_4, heard_33])
    assert (out[0]["end"], out[1]["start"]) == (10.6, 11.29)         # Léna comes in before the old cut
    assert (out[2]["end"], out[3]["start"]) == (90.58, 91.66)        # "le seum" no longer in Marine's shot
    # the same turn heard from another window: Whisper stretched "seum" and "Alors" over the silence between them
    heard_33b = [["le", 90.18, 90.36], ["seum", 90.36, 91.34], ["Alors", 91.34, 92.10], ["on...", 92.10, 92.44]]
    assert listen.refine_turns(lines, [heard_4, heard_33b])[3]["start"] == 91.65
    # "c" + "'est" stretched over Léna's end, never heard (45.78 to 48.38): "C'est" starts just before its end
    turn = [{"i": 15, "singer": "Léna", "text": "à deux centimètres par heure.", "start": 45.0, "end": 47.28},
            {"i": 16, "singer": "Marine Lepen", "text": "C'est une simple formalité", "start": 48.28, "end": 50.78}]
    stretched = [["C", 45.78, 46.90], ["'est", 46.90, 48.38], ["une", 48.38, 48.52], ["simple", 48.52, 49.30]]
    assert listen.refine_turns(turn, [stretched])[1]["start"] == 47.93
    far = [[w, s + 5, e + 5] for w, s, e in heard_33]                # words heard too far off: not trusted
    assert listen.refine_turns(lines, [[], far])[3]["start"] == 89.96


def test_a_singer_off_screen_is_muted_in_the_sound_ltx_animates_on():
    from animstudio.api.animations import off_screen
    from animstudio.core.schemas import Scene
    moments = [{"start": 8.82, "end": 11.14, "sung": True, "singer": "Gang", "lines": [{"singer": "Gang", "text": "r"}]},
               {"start": 11.14, "end": 13.7, "sung": True, "singer": "lena", "lines": [{"singer": "lena", "text": "l"}]},
               {"start": 13.7, "end": 15.0, "sung": False, "singer": "", "lines": []}]
    cast = {"lena", "marine-lepen"}
    marine = Scene(project_id="p", order=3, start_s=8.82, duration_s=2.9, characters=["marine-lepen"])
    assert off_screen(moments, cast, marine, 12.0) == [(11.14, 12.0)]   # the chorus kept, Léna's words muted
    both = marine.model_copy(update={"characters": ["marine-lepen", "lena"]})
    assert off_screen(moments, cast, both, 12.0) == []
    # 18 Dec 2026: lips off, no voice at all, not even the one of a singer in the shot (Baptiste sang in his era shots)
    quiet = both.model_copy(update={"lips_off": True})
    assert off_screen(moments, cast, quiet, 14.0) == [(8.82, 11.14), (11.14, 13.7)]


def test_the_shots_are_cut_on_the_bars_with_whole_phrases():
    """17 Dec 2026, from a clip the author found well cut: every cut on a bar, 2 or 4 bars a shot, the sung phrases
    whole, a new singer's shot starting on the bar before their first word, the author's times kept."""
    from animstudio.pipeline import listen
    bar = 2.0                                                    # 120 bpm
    def m(a, b, singer="", text=""):
        return {"start": a, "end": b, "sung": bool(singer), "singer": singer, "text": text,
                "lines": [{"singer": singer, "text": text}] if singer else []}
    # sung phrases come in just before a bar, as sung (bars at 0.5, 2.5, 4.5...)
    moments = [m(0, 1.0), m(1.0, 6.4, "marine", "une longue phrase"), m(6.4, 10.4, "marine", "une autre"),
               m(10.4, 13.2, "lena", "la réponse"), m(13.2, 24.0)]
    cuts = listen.bar_cuts(moments, bar, 0.5, [])
    assert cuts[0] == 0.0 and all(abs((c - 0.5) / bar - round((c - 0.5) / bar)) < 0.01 for c in cuts[1:])
    assert 6.5 in cuts and 10.5 in cuts                          # Léna's shot starts on the bar of her first word
    assert not any(1.3 < c < 6.1 for c in cuts)                  # the long phrase is never cut
    lengths = [b - a for a, b in zip(cuts, cuts[1:] + [24.0])]
    assert all(l >= 3.0 for l in lengths[1:-1]) and max(lengths) <= 7.5
    # the author's time (« 0:16 ») becomes a cut on its nearest bar; « 0:10 » is Léna coming in, not a second cut
    assert 16.5 in listen.bar_cuts(moments, bar, 0.5, [{"start": 16, "end": 20, "text": "plan sur Mélenchon"}])
    assert listen.bar_cuts(moments, bar, 0.5, [{"start": 10, "end": 13, "text": "Léna"}]) == cuts
    # a pickup: Léna's first word 0.3 s before the downbeat, her shot starts on that downbeat
    late = [*moments[:2], m(6.4, 10.2, "marine", "une autre"), m(10.2, 13.2, "lena", "la réponse"), moments[4]]
    assert 10.5 in listen.bar_cuts(late, bar, 0.5, []) and 8.5 not in listen.bar_cuts(late, bar, 0.5, [])
    # no bar near her first word (11.4): her shot starts on the nearest beat (11.5), not a whole bar early
    off = [*moments[:2], m(6.4, 11.4, "marine", "une autre"), m(11.4, 13.2, "lena", "la réponse"), moments[4]]
    got = listen.bar_cuts(off, bar, 0.5, [])
    assert 11.5 in got and 10.5 not in got


def test_the_bars_are_found_on_the_downbeats(tmp_path):
    import wave
    import numpy as np
    from animstudio.pipeline import listen
    rate, bar, first = 8000, 2.0, 0.37
    x = np.zeros(int(rate * 12), np.float32)
    for k in range(24):                                          # four beats a bar, the first one louder
        at = int((first + k * bar / 4) * rate)
        x[at:at + 400] = np.sin(np.arange(400) / 3) * (0.9 if k % 4 == 0 else 0.3)
    f = tmp_path / "clics.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes((x * 32000).astype(np.int16).tobytes())
    assert abs(listen.bar_phase(f, bar) - first) <= 0.02


def test_the_author_ends_the_clip_with_fin():
    from animstudio.pipeline import listen
    script = "0:00-0:07 Marine sur scène\n1:21-1:25 Bardella en solo\n1:25 fin\n"
    assert listen.clip_end(script) == 85.0 and listen.clip_end("0:00 Marine") is None
    assert [d["text"] for d in listen.author_directions(script)] == ["Marine sur scène", "Bardella en solo"]
    moments = [{"start": 0.0, "end": 80.0}, {"start": 80.0, "end": 88.0}, {"start": 88.0, "end": 134.0}]
    assert listen.until(moments, 85.0) == [{"start": 0.0, "end": 80.0}, {"start": 80.0, "end": 85.0}]


def test_a_line_the_scene_gives_to_someone_on_screen_is_not_muted():
    from animstudio.api.animations import off_screen
    from animstudio.core.schemas import DialogueLine, Scene
    moments = [{"start": 66.4, "end": 70.1, "sung": True, "singer": "lena",
                "lines": [{"singer": "lena", "text": "C'est courageux."}]}]
    shot = Scene(project_id="p", order=13, start_s=66.4, duration_s=3.7, characters=["jordan-bardella", "marine-lepen"])
    cast = {"lena", "jordan-bardella", "marine-lepen"}
    assert off_screen(moments, cast, shot, 70.1) == [(66.4, 70.1)]
    sung = shot.model_copy(update={"dialogues": [DialogueLine(character="jordan-bardella", line="C'est courageux.")]})
    assert off_screen(moments, cast, sung, 70.1) == []


def _clicks(path, bpm, seconds=60.0, rate=8000):
    import wave
    import numpy as np
    x = np.zeros(int(rate * seconds), np.float32)
    beat = 60 / bpm
    for k in range(int(seconds / beat)):
        at = int((0.2 + k * beat) * rate)
        x[at:at + 300] = np.sin(np.arange(300) / 3)[: len(x[at:at + 300])] * (0.9 if k % 4 == 0 else 0.6)
        half = int((0.2 + (k + 0.5) * beat) * rate)                 # eighth notes, softer: not the beat
        x[half:half + 200] = np.sin(np.arange(200) / 3)[: len(x[half:half + 200])] * 0.2
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes((x * 32000).astype(np.int16).tobytes())
    return path


@needs_ffmpeg
def test_the_tempo_is_measured_on_the_song(tmp_path):
    """17 Dec 2026: HeartMuLa's tirage 1 plays 156 bpm, asked for 129; a ballad's eighth notes are not its beat."""
    from animstudio.pipeline import listen
    assert abs(listen.tempo(_clicks(tmp_path / "ballade.wav", 83)) - 83) <= 1
    assert abs(listen.tempo(_clicks(tmp_path / "rock.wav", 128)) - 128) <= 2


def test_the_author_starts_the_clip_with_debut():
    from animstudio.pipeline import listen
    script = "enlever l'intro\n0:25 début\n0:25 - 0:36\nmarin / marine\n1:51 fin\n"
    assert listen.clip_start(script) == 25.0 and listen.clip_start("0:25 marins") is None
    assert [d["text"] for d in listen.author_directions(script)] == ["marin / marine"]
    moments = [{"start": 0.0, "end": 23.0}, {"start": 23.0, "end": 30.0}, {"start": 30.0, "end": 40.0}]
    assert listen.since(moments, 24.1) == [{"start": 24.1, "end": 30.0}, {"start": 30.0, "end": 40.0}]
    # the bar cuts and a hand cut start there, not at 0
    def m(a, b, singer="", text=""):
        return {"start": a, "end": b, "sung": bool(singer), "singer": singer, "text": text,
                "lines": [{"singer": singer, "text": text}] if singer else []}
    late = [m(24.1, 30.0, "bap", "c'est pas rien nous deux"), m(30.0, 40.0)]
    cuts = listen.bar_cuts(late, 2.0, 0.1, [])
    assert cuts[0] == 24.1 and all(c >= 24.1 for c in cuts)


def test_the_phrases_of_an_imported_song():
    from animstudio.pipeline import listen
    words = [["C", 23.6, 23.7], ["'est", 23.7, 23.9], ["pas", 23.9, 24.2], ["rien", 24.2, 24.6], ["nous", 24.6, 25.0],
             ["deux,", 25.0, 25.6], ["c'est", 25.9, 26.2], ["l'Atlantique", 26.2, 27.0], ["Malgré", 51.8, 52.2],
             ["tout", 52.2, 52.6]]
    lines = listen.phrases(words)
    assert [x["text"] for x in lines] == ["C'est pas rien nous deux,", "c'est l'Atlantique", "Malgré tout"]
    assert lines[0]["start"] == 23.6 and lines[2]["start"] == 51.8
    held = listen.phrases([["C'est", 49.1, 50.08], ["nous,", 50.08, 51.24], ["ou", 51.8, 55.76], ["rien", 55.76, 56.78]])
    assert [(x["text"], x["start"]) for x in held] == [("C'est nous,", 49.1), ("ou rien", 51.8)]   # a held note
    assert listen.tempo.__doc__ and listen.phrases([]) == []


@needs_ffmpeg
def test_a_song_file_becomes_the_projects_song(client, context, monkeypatch, tmp_path):
    """17 Dec 2026: Vianney's song for a clip of the author and his partner, whole, sung on screen by the author."""
    import json as _json
    from animstudio.production import song
    pid = client.post("/api/projects", json={"title": "Clip", "mode": "musique"}).json()["id"]
    client.post("/api/characters", json={"name": "Bap"})
    client.post(f"/api/projects/{pid}/cast", json={"slug": "bap"})
    heard = {"text": "C'est pas rien nous deux, Malgré tout",
             "words": [["C'est", 2.0, 2.3], ["pas", 2.3, 2.6], ["rien", 2.6, 3.0], ["nous", 3.0, 3.3], ["deux,", 3.3, 3.9],
                       ["Malgré", 12.0, 12.4], ["tout", 12.4, 12.9]]}
    monkeypatch.setattr(song.clip_check, "transcribe_words", lambda wavs: [heard for _ in wavs])
    f = _clicks(tmp_path / "Vianney - chanson.wav", 83, seconds=20.0)
    url = f"/api/projects/{pid}/music/import"
    assert client.post(url, files={"file": (f.name, f.read_bytes())}, data={"singer": "inconnu"}).status_code == 400
    r = client.post(url, files={"file": (f.name, f.read_bytes())}, data={"singer": "bap"})
    assert r.status_code == 200, r.text
    info = _json.loads((context.storage.path(f"projects/{pid}/musique") / "proposition_1.json").read_text())
    assert info["model"] == "import" and abs(info["bpm"] - 83) <= 1 and info["cut_s"][0] == 0.0
    assert [x["text"] for x in info["lines"]] == ["C'est pas rien nous deux,", "Malgré tout"]
    assert info["lines"][0]["singer"] == "Bap" and info["song"]["sections"][1]["lines"][0]["singer"] == "bap"
    assert client.get(f"/api/projects/{pid}").json()["music_chosen"] == "proposition_1.flac"


def test_a_clip_that_starts_after_the_intro_keeps_its_start_when_a_duration_changes():
    from animstudio.core.repository import with_timecodes
    from animstudio.core.schemas import Scene
    shots = [Scene(project_id="p", order=i, duration_s=d, start_s=s) for i, (d, s) in enumerate([(5.8, 23.78), (5.8, 29.57)])]
    shots[0].duration_s = 6.0
    assert [x.start_s for x in with_timecodes(shots)] == [23.78, 29.78]
    story = [Scene(project_id="p", order=i, duration_s=3.0) for i in range(2)]
    assert [x.start_s for x in with_timecodes(story)] == [0.0, 3.0]


def test_the_hook_is_cut_in_two_bar_shots():
    """18 Dec 2026: episode 11 opened on shots of 7.3 and 6.5 s, held phrases never cut. The first ten seconds are
    cut every 2 bars, in a held phrase if need be; after them the phrases stay whole."""
    from animstudio.pipeline import listen
    bar = 240 / 156
    def m(a, b, singer="", text=""):
        return {"start": a, "end": b, "sung": bool(singer), "singer": singer, "text": text,
                "lines": [{"singer": singer, "text": text}] if singer else []}
    moments = [m(0, 1.7), m(1.7, 6.8, "marine", "une phrase tenue"), m(6.8, 11.9, "marine", "une autre"),
               m(11.9, 14.0), m(14.0, 19.0, "marine", "encore une"), m(19.0, 30.0, "lena", "la réponse")]
    cuts = listen.bar_cuts(moments, bar, 0.0, [])
    hook = [b - a for a, b in zip(cuts, cuts[1:]) if a < 10]
    assert hook and all(l <= 2 * bar + 0.05 for l in hook)
    assert not any(14.0 + 0.6 < c < 19.0 - 0.6 for c in cuts)           # after the hook, a phrase is never cut
