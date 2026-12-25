import json

import pytest

from media_manager import cli, config, formats
from media_manager.errors import UsageError


def test_help_is_shown_without_arguments(capsys):
    assert cli.main([]) == 0
    assert "Usage:" in capsys.readouterr().out


def test_folder_changes_both_kinds(home):
    target = home / "My Files"
    assert cli.main(["folder", str(target)]) == 0
    settings = config.load()
    assert settings.audio_folder == settings.video_folder == target
    assert target.is_dir()


def test_folder_changes_one_kind(home):
    assert cli.main(["folder", "audio", str(home / "music")]) == 0
    settings = config.load()
    assert settings.audio_folder == home / "music"
    assert settings.video_folder == home / "Downloads"


def test_folder_reset(home):
    cli.main(["folder", str(home / "elsewhere")])
    assert cli.main(["folder", "reset"]) == 0
    assert config.load().audio_folder == home / "Downloads"


def test_unquoted_folder_is_refused(home, capsys):
    assert cli.main(["folder", "My", "Music"]) == 2
    assert '"My Music"' in capsys.readouterr().err


def test_default_format(home):
    assert cli.main(["default", ".MP3"]) == 0
    assert config.load().default_format == "mp3"
    assert cli.main(["default", "mp5"]) == 2
    assert cli.main(["default", "jpg"]) == 2
    assert config.load().default_format == "mp3"


def test_damaged_settings_are_reported(home, capsys):
    config.config_file().parent.mkdir()
    config.config_file().write_text("{oops")
    assert cli.main(["config"]) == 1
    assert "Delete it to start over" in capsys.readouterr().err


def test_unknown_settings_are_ignored(home):
    config.config_file().parent.mkdir()
    config.config_file().write_text(json.dumps({"default_format": "mp5", "audio_folder": 4}))
    assert config.load() == config.defaults()


@pytest.mark.parametrize("items", [["https://a.example/x", "mp3"], ["MP3", "https://a.example/x"]])
def test_links_and_formats_in_any_order(items):
    links, fmt = cli.sort_items(items)
    assert links == ["https://a.example/x"]
    assert fmt.name == "mp3"


def test_link_without_scheme():
    assert cli.as_link("youtu.be/abc") == "https://youtu.be/abc"
    assert cli.as_link("file:///etc/passwd") is None
    assert cli.as_link("mp5") is None


@pytest.mark.parametrize(
    "items",
    [["mp3"], ["https://a.example/x", "mp3", "mp4"], ["https://a.example/x", "mp5"], ["https://a.example/x", "gif"]],
)
def test_bad_items(items):
    with pytest.raises(UsageError):
        cli.sort_items(items)


@pytest.mark.parametrize(
    ("text", "name", "expected"),
    [("720p", "mp4", 720), ("4K", "mp4", 2160), ("best", "mp4", "best"), ("192k", "mp3", 192), (None, "mp3", None)],
)
def test_quality(text, name, expected):
    assert formats.parse_quality(text, formats.find(name)) == expected


@pytest.mark.parametrize(("text", "name"), [("720", "mp3"), ("5", "mp4"), ("high", "mp4"), ("", "mp3")])
def test_bad_quality(text, name):
    with pytest.raises(UsageError):
        formats.parse_quality(text, formats.find(name))
