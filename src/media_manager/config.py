import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import formats
from .errors import AppError

APP_FOLDER = "media-manager-cli"


def _base(variable, fallback):
    value = os.environ.get(variable)
    return Path(value) if value and Path(value).is_absolute() else fallback


def config_folder():
    if os.name == "nt":
        return _base("APPDATA", Path.home() / "AppData" / "Roaming") / APP_FOLDER
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_FOLDER
    return _base("XDG_CONFIG_HOME", Path.home() / ".config") / APP_FOLDER


def data_folder():
    if os.name == "nt":
        return _base("LOCALAPPDATA", Path.home() / "AppData" / "Local") / APP_FOLDER
    if sys.platform == "darwin":
        return config_folder()
    return _base("XDG_DATA_HOME", Path.home() / ".local" / "share") / APP_FOLDER


def config_file():
    return config_folder() / "config.json"


def downloads_folder():
    if sys.platform.startswith("linux"):
        listing = _base("XDG_CONFIG_HOME", Path.home() / ".config") / "user-dirs.dirs"
        try:
            match = re.search(r'^XDG_DOWNLOAD_DIR="(.+)"', listing.read_text(encoding="utf-8"), re.MULTILINE)
        except (OSError, UnicodeDecodeError):
            match = None
        if match:
            folder = Path(match.group(1).replace("$HOME", str(Path.home())))
            if folder.is_absolute():
                return folder
    return Path.home() / "Downloads"


@dataclass
class Settings:
    audio_folder: Path
    video_folder: Path
    default_format: str

    def folder_for(self, fmt):
        return self.video_folder if fmt.is_video else self.audio_folder


def defaults():
    downloads = downloads_folder()
    return Settings(downloads, downloads, "mp4")


def load():
    settings = defaults()
    path = config_file()
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return settings
    except (OSError, ValueError) as error:
        raise AppError(f"Can't read the settings file {path}: {error}\nDelete it to start over.") from error
    if not isinstance(stored, dict):
        raise AppError(f"The settings file {path} is damaged. Delete it to start over.")
    for key in ("audio_folder", "video_folder"):
        value = stored.get(key)
        if isinstance(value, str) and value:
            setattr(settings, key, Path(value))
    name = stored.get("default_format")
    if name in formats.names("audio", "video"):
        settings.default_format = name
    return settings


def save(settings):
    path = config_file()
    stored = {
        "audio_folder": str(settings.audio_folder),
        "video_folder": str(settings.video_folder),
        "default_format": settings.default_format,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
        draft.replace(path)
    except OSError as error:
        raise AppError(f"Can't save settings to {path}: {error}") from error


def usable_folder(text):
    folder = Path(os.path.abspath(Path(text).expanduser()))
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise AppError(f"Can't use the folder {folder}: {error.strerror or error}") from error
    if not os.access(folder, os.W_OK):
        raise AppError(f"You don't have permission to save files in {folder}")
    return folder
