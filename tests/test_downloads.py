import pytest

from media_manager import cli, ffmpeg, formats
from media_manager.downloader import explain

CODECS = {
    "mp3": ("mp3", None),
    "ogg": ("vorbis", None),
    "wav": ("pcm_s16le", None),
    "flac": ("flac", None),
    "m4a": ("aac", None),
    "opus": ("opus", None),
    "mp4": ("aac", "h264"),
    "mov": ("aac", "h264"),
    "mkv": ("aac", "h264"),
    "webm": ("opus", "vp9"),
}


@pytest.fixture(autouse=True)
def use_test_folders(home):
    return home


def files(folder):
    return sorted(path.name for path in folder.rglob("*") if path.is_file())


@pytest.mark.parametrize("name", formats.names("audio", "video"))
def test_every_format(site, tools, tmp_path, name):
    assert cli.main([f"{site}/clip.mp4", name, "--to", str(tmp_path / "out")]) == 0
    assert files(tmp_path / "out") == [f"clip.{name}"]
    media = ffmpeg.probe(tools, tmp_path / "out" / f"clip.{name}")
    assert (media.audio_codec, media.video_codec) == CODECS[name]
    assert media.duration == pytest.approx(1, abs=0.2)


def test_mov_converts_web_video(site, tools, tmp_path):
    assert cli.main([f"{site}/clip.webm", "mov", "--to", str(tmp_path)]) == 0
    media = ffmpeg.probe(tools, tmp_path / "clip.mov")
    assert (media.audio_codec, media.video_codec) == ("aac", "h264")


@pytest.mark.parametrize(("quality", "codec"), [(None, "h264"), ("720", "h264"), ("4k", "vp9"), ("best", "vp9")])
def test_mp4_only_converts_up_to_full_hd(site, tools, tmp_path, quality, codec):
    options = ["--quality", quality] if quality else []
    assert cli.main([f"{site}/clip.webm", "mp4", *options, "--to", str(tmp_path)]) == 0
    assert ffmpeg.probe(tools, tmp_path / "clip.mp4").video_codec == codec


def test_existing_files_are_kept(site, tmp_path):
    (tmp_path / "clip.mp3").write_text("mine")
    assert cli.main([f"{site}/clip.mp4", "mp3", "--to", str(tmp_path)]) == 0
    assert (tmp_path / "clip.mp3").read_text() == "mine"
    assert (tmp_path / "clip (2).mp3").stat().st_size > 100


def test_default_folder_and_format(site, home):
    assert cli.main([f"{site}/clip.mp4"]) == 0
    assert files(home / "Downloads") == ["clip.mp4"]


def test_playlist_needs_permission(site, tmp_path, capsys):
    assert cli.main([f"{site}/playlist.html", "mp3", "--to", str(tmp_path / "out")]) == 1
    assert "--playlist" in capsys.readouterr().err
    assert files(tmp_path / "out") == []


def test_playlist(site, tmp_path):
    assert cli.main([f"{site}/playlist.html", "mp3", "--playlist", "--to", str(tmp_path / "out")]) == 0
    assert len(files(tmp_path / "out")) == 2


def test_one_bad_link_does_not_stop_the_rest(site, tmp_path, capsys):
    links = [f"{site}/missing.mp4", f"{site}/clip.mp4"]
    assert cli.main([*links, "mp3", "--to", str(tmp_path / "out")]) == 1
    assert files(tmp_path / "out") == ["clip.mp3"]
    assert "404" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("page", "name", "message"),
    [
        ("silent.mp4", "mp3", "no sound"),
        ("sound.mp3", "mp4", "only has audio"),
        ("empty.html", "mp3", "no video or audio"),
    ],
)
def test_clear_errors(site, tmp_path, capsys, page, name, message):
    assert cli.main([f"{site}/{page}", name, "--to", str(tmp_path / "out")]) == 1
    assert message in capsys.readouterr().err
    assert list((tmp_path / "out").iterdir()) == []


def test_error_messages_are_cleaned():
    assert explain("ERROR: [youtube] abc123: Video unavailable") == "Video unavailable"
    assert "update" in explain("ERROR: [x] 1: Broken; please report this issue on GitHub")


def test_sign_in_errors_suggest_the_browser_option():
    message = "ERROR: [Reddit] 1: Account authentication is required. Use --cookies-from-browser"
    assert "--browser" in explain(message)
    assert "in firefox" in explain(message, "firefox")


def test_unknown_browser(site, capsys):
    assert cli.main([f"{site}/clip.mp4", "mp3", "--browser", "netscape"]) == 2
    assert "firefox" in capsys.readouterr().err
