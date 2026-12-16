import numpy as np

from animstudio.pipeline import clip_check


def test_sync_correlation_finds_a_mouth_that_follows_the_voice_even_late():
    rng = np.random.default_rng(0)
    voice = np.abs(np.sin(np.arange(75) / 3)) + 0.1 * rng.random(75)
    late = np.roll(voice, 2) + 0.05 * rng.random(75)          # the mouth 2 frames behind the voice
    shut = 0.01 * rng.random(75)
    assert clip_check.sync_correlation(late, voice) > 0.9
    assert clip_check.sync_correlation(shut, voice) < 0.4
    holes = late.copy()
    holes[::3] = np.nan                                       # frames without a face are left out
    assert clip_check.sync_correlation(holes, voice) > 0.9
    assert clip_check.sync_correlation(np.full(75, np.nan), voice) == -1.0


def test_heard_ratio_catches_a_wrong_name_and_an_added_first_word():
    assert clip_check.heard_ratio("Léna, c'est l'enfer !", "Léna, c'est l'enfer.") == 1.0
    assert clip_check.heard_ratio("Léna, c'est l'enfer !", "Gléna, c'est l'enfer.") < clip_check.VOICE_MIN
    assert clip_check.heard_ratio("On a besoin d'un agenda optimisé.", "Et on a besoin d'un agenda optimisé.") \
        < clip_check.VOICE_MIN
    assert clip_check.heard_ratio("C'est juste avant le premier tour !", "C'est juste avant le premier tour") == 1.0
    assert clip_check.heard_ratio("Bonjour", "") == 0.0


def test_said_ratio_accepts_the_pronunciation_or_the_words():
    line = {"id": "s11_0", "text": "For sure !", "say": "Fore shour !"}
    assert clip_check.said_ratio(line, "for sure.") == 1.0
    assert clip_check.said_ratio(line, "Fore shour.") == 1.0
    assert clip_check.said_ratio(line, "force.") < clip_check.VOICE_MIN
    assert clip_check.said_ratio({"id": "x", "text": "Bonjour"}, "Bonjour") == 1.0


def test_a_scene_made_again_gets_a_new_take():
    from types import SimpleNamespace as NS
    from animstudio.production.episode import take_seed
    first = NS(versions=[NS(kind="image")])
    again = NS(versions=[NS(kind="image"), NS(kind="video")])
    assert take_seed(first, 1234) == 1234
    assert take_seed(again, 1234) != 1234


def test_a_recording_that_starts_with_words_its_text_lacks_is_caught():
    from animstudio.pipeline.clip_check import extra_lead
    text = "je vais vous provoquer un petit peu"
    assert extra_lead(text, "et je vais vous provoquer un petit peu") == "et"
    assert extra_lead(text, "Je vais vous provoquer un petit peu") == ""
    assert extra_lead("Quand je suis, je n'ai pas besoin", "quand j'ai pas besoin") == ""   # misheard, not extra
    assert extra_lead(text, "") == ""


def test_the_noise_before_the_first_word_is_measured(tmp_path):
    import subprocess
    rate = 16000
    t = np.arange(int(0.5 * rate)) / rate
    rng = np.random.default_rng(1)
    hiss = 0.05 * rng.standard_normal(int(0.08 * rate))                 # a weak "ts"
    gap = np.zeros(int(0.05 * rate))
    vowel = 0.8 * np.sin(2 * np.pi * 150 * t)                           # "Alors": voiced at once
    wav = tmp_path / "take.wav"
    raw = tmp_path / "take.f32"
    np.concatenate([hiss, gap, vowel]).astype(np.float32).tofile(raw)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", str(raw), str(wav)],
                   check=True)
    assert 0.11 <= clip_check.lead_noise(wav, "Alors, convaincue ?") <= 0.13
    assert clip_check.lead_noise(wav, "For sure !") < 0.02              # room left for the F
