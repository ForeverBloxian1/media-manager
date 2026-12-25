import subprocess

import pytest

from media_manager import cli, ffmpeg, formats

PICTURE = ("-f", "lavfi", "-i", "testsrc=size=640x360:rate=20:duration=1")
SOUND = ("-f", "lavfi", "-i", "sine=frequency=440:duration=1")


@pytest.fixture
def make(tools, tmp_path):
    def create(name, *arguments):
        command = [tools.ffmpeg, "-y", "-loglevel", "error", *arguments, tmp_path / name]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL)
        return str(tmp_path / name)

    return create


@pytest.fixture
def look(tools, tmp_path):
    return lambda name: ffmpeg.probe(tools, tmp_path / name)


@pytest.fixture
def clip(make):
    return make("clip.mkv", *PICTURE, *SOUND, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "flac")


@pytest.fixture
def photo(make):
    return make("photo.png", "-f", "lavfi", "-i", "color=red@0.0:size=60x40,format=rgba", "-frames:v", "1")


def pixel(tools, path):
    command = [tools.ffmpeg, "-loglevel", "error", "-i", path, "-frames:v", "1", "-vf", "format=rgba,crop=1:1:5:5"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgba", "-"]
    return tuple(subprocess.run(command, check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout)


@pytest.mark.parametrize("name", formats.names("audio"))
def test_video_to_audio(clip, look, name):
    assert cli.main(["convert", clip, name]) == 0
    media = look(f"clip.{name}")
    assert media.audio_codec and media.video_codec is None
    assert media.duration == pytest.approx(1, abs=0.2)


@pytest.mark.parametrize("name", ["mp4", "mov", "webm"])
def test_video_to_video(clip, look, name):
    assert cli.main(["convert", clip, name]) == 0
    media = look(f"clip.{name}")
    assert media.audio_codec and media.video_codec
    assert (media.width, media.height) == (640, 360)


@pytest.mark.parametrize("source", ["png", "jpg", "webp", "gif"])
@pytest.mark.parametrize("target", ["png", "jpg", "webp", "gif"])
def test_images(make, photo, look, source, target):
    if source != "png":
        assert cli.main(["convert", photo, source]) == 0
    assert cli.main(["convert", photo.replace(".png", f".{source}"), f"{photo[:-10]}/out.{target}"]) == 0
    media = look(f"out.{target}")
    assert (media.width, media.height) == (60, 40)


def test_transparency(photo, tools, tmp_path):
    assert cli.main(["convert", photo, "jpg"]) == 0
    assert cli.main(["convert", photo, "webp"]) == 0
    assert min(pixel(tools, tmp_path / "photo.jpg")) > 250
    assert pixel(tools, tmp_path / "photo.webp")[3] == 0


def test_video_to_gif_and_back(clip, look, tmp_path):
    assert cli.main(["convert", clip, "gif", "--quality", "180"]) == 0
    gif = look("clip.gif")
    assert (gif.width, gif.height) == (320, 180)
    assert gif.duration == pytest.approx(1, abs=0.2)
    assert cli.main(["convert", str(tmp_path / "clip.gif"), "mp4"]) == 0
    assert look("clip.mp4").video_codec == "h264"


def test_quality_shrinks_but_never_enlarges(clip, look, tmp_path):
    assert cli.main(["convert", clip, str(tmp_path / "small.mp4"), "--quality", "180"]) == 0
    assert cli.main(["convert", clip, str(tmp_path / "large.mp4"), "--quality", "1080"]) == 0
    assert look("small.mp4").height == 180
    assert look("large.mp4").height == 360


def test_unusual_colors_and_sizes_become_playable(make, look):
    source = make("odd.mkv", *PICTURE, "-vf", "crop=321:201", "-c:v", "libx264", "-pix_fmt", "yuv444p")
    assert cli.main(["convert", source, "mp4"]) == 0
    media = look("odd.mp4")
    assert (media.width, media.height, media.pixel_format) == (320, 200, "yuv420p")


def test_all_audio_tracks_are_kept(make, look):
    source = make("two.mkv", *PICTURE, *SOUND, *SOUND, "-map", "0", "-map", "1", "-map", "2", "-c:a", "flac")
    assert cli.main(["convert", source, "mp4"]) == 0
    assert look("two.mp4").audio_codecs == ("aac", "aac")


def test_high_resolution_audio_is_kept(make, look):
    source = make("master.flac", *SOUND, "-c:a", "flac", "-sample_fmt", "s32")
    assert look("master.flac").audio_depth == 24
    assert cli.main(["convert", source, "wav"]) == 0
    assert look("master.wav").audio_codec == "pcm_s24le"


@pytest.mark.parametrize("name", ["m4a", "flac", "mp3"])
def test_tags_and_cover_are_kept(make, tools, tmp_path, look, name):
    tags = ("-metadata", "title=Song", "-metadata", "artist=Singer")
    cover = make("cover.png", "-f", "lavfi", "-i", "color=blue:size=50x50", "-frames:v", "1")
    source = make(
        "song.mp3", *SOUND, "-i", cover, "-map", "0", "-map", "1", "-c:v", "copy",
        "-disposition:v", "attached_pic", *tags,
    )
    assert cli.main(["convert", source, str(tmp_path / f"new.{name}")]) == 0
    assert look(f"new.{name}").cover is not None
    assert read_tags(tools, tmp_path / f"new.{name}") == ("Song", "Singer")


def test_tags_survive_ogg(make, tools, tmp_path):
    source = make("song.ogg", *SOUND, "-c:a", "libvorbis", "-metadata", "title=Song", "-metadata", "artist=Singer")
    assert cli.main(["convert", source, "mp3"]) == 0
    assert read_tags(tools, tmp_path / "song.mp3") == ("Song", "Singer")


def read_tags(tools, path):
    found = []
    for name in ("title", "artist"):
        command = [tools.ffprobe, "-v", "error", "-show_entries", f"format_tags={name}", "-of", "csv=p=0", path]
        found.append(subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip())
    return tuple(found)


def test_originals_are_never_replaced(clip, tmp_path):
    before = (tmp_path / "clip.mkv").read_bytes()
    assert cli.main(["convert", clip, "mkv"]) == 0
    assert (tmp_path / "clip.mkv").read_bytes() == before
    assert (tmp_path / "clip (2).mkv").is_file()


def test_existing_output_name_is_refused(clip, tmp_path, capsys):
    (tmp_path / "done.mp4").write_text("mine")
    assert cli.main(["convert", clip, str(tmp_path / "done.mp4")]) == 2
    assert "already exists" in capsys.readouterr().err
    assert (tmp_path / "done.mp4").read_text() == "mine"


def test_several_files_and_wildcards(make, tmp_path):
    make("a.wav", *SOUND)
    make("b.wav", *SOUND)
    (tmp_path / "c.wav").write_text("not audio")
    assert cli.main(["convert", str(tmp_path / "*.wav"), "mp3", "--to", str(tmp_path / "out")]) == 1
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["a.mp3", "b.mp3"]


def test_clear_errors(clip, photo, make, tmp_path, capsys):
    song = make("song.mp3", *SOUND)
    cases = [
        ([clip, "png"], 1, "That's a video"),
        ([photo, "mp4"], 1, "That's an image"),
        ([photo, "mp3"], 1, "That's an image"),
        ([song, "mp4"], 1, "only has audio"),
        ([song, "jpg"], 1, "only has audio"),
        ([str(tmp_path / "missing.wav"), "mp3"], 1, "Can't find"),
        ([str(tmp_path), "mp3"], 1, "is a folder"),
        ([song], 2, "Add a file and a format"),
        ([song, "mp5"], 2, "isn't a format"),
        ([song, "wav", "ogg"], 2, "one format"),
    ]
    for arguments, code, message in cases:
        assert cli.main(["convert", *arguments]) == code
        assert message in capsys.readouterr().err


def test_downloading_a_file_points_to_convert(clip, capsys):
    assert cli.main([clip, "mp3"]) == 2
    assert "media-manager convert" in capsys.readouterr().err
