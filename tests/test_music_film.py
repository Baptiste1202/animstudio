"""Music mode's film: the shots joined on the song's timeline, the song whole underneath."""
import subprocess

from animstudio.core.schemas import Project, Scene
from animstudio.production import music_film
from tests.conftest import needs_ffmpeg


def _probe(path, entry):
    return subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", entry,
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()


@needs_ffmpeg
def test_the_shots_are_laid_on_the_song_and_a_missing_one_holds_the_previous_picture(context):
    project = Project(slug="t", title="T", mode="musique", music_chosen="proposition_1.flac")
    song = context.storage.path(f"projects/{project.id}/musique/proposition_1.flac")
    song.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=5.5", str(song)], check=True)
    scenes = []
    for i, (start, length, clip) in enumerate([(0.0, 2.0, 2.5), (2.0, 1.5, None), (3.5, 1.5, 1.0)]):
        s = Scene(project_id=project.id, order=i, start_s=start, duration_s=length)
        if clip:
            s.video_path = f"projects/{project.id}/scenes/{s.id}/video_v1.mp4"
            out = context.storage.path(s.video_path)
            out.parent.mkdir(parents=True)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=duration={clip}:size=72x128:rate=24",
                            str(out)], check=True)
        scenes.append(s)
    project.scenes = scenes
    # the last shot runs to the song's end; frames counted on the film's timeline, rounding never piles up
    assert music_film.slots(project, 5.5) == [(0, 48), (48, 36), (84, 48)]
    res = music_film.build(context, project)
    assert res["held"] == [2] and res["seconds"] == 5.5     # no video for shot 2: shot 1's picture held
    film = context.storage.path(f"projects/{project.id}/film/episode.mp4")
    assert _probe(film, "stream=nb_read_frames") == "132" and _probe(film, "stream=width,height") == "1080,1920"
    audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=duration",
                            "-of", "csv=p=0", str(film)], capture_output=True, text=True).stdout.strip()
    assert abs(float(audio) - 5.5) < 0.05
    # the clip ended before the song (« 1:25 fin »): the last shot keeps its length, the music fades out
    short = project.model_copy(update={"scenes": scenes[:2]})
    assert music_film.slots(short, 5.5) == [(0, 48), (48, 84)]      # 2 s left: the last shot runs to the end
    assert music_film.slots(short, 9.0) == [(0, 48), (48, 36)]      # 5.5 s left: the clip stops with its shot
    # the film notes what it took: a version chosen since, or a shot put out of the edit, makes it outdated
    assert music_film.outdated(context, project) == []
    redone = project.model_copy(update={"scenes": [scenes[0].model_copy(update={"video_path": "autre.mp4"}),
                                                   *scenes[1:]]})
    assert music_film.outdated(context, redone) == [1]
    out_of_edit = project.model_copy(update={"scenes": [*scenes[:2], scenes[2].model_copy(update={"in_edit": False})]})
    assert music_film.outdated(context, out_of_edit) == [3]
    other = project.model_copy(update={"mode": "dessin_anime"})
    try:
        music_film.build(context, other)
        raise AssertionError("a story project has no song to lay")
    except ValueError:
        pass
