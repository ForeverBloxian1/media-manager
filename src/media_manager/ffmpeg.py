import hashlib
import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import certifi

from . import __version__, config
from .console import readable_size
from .errors import AppError

BUILDS = "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest"
PACKAGES = {
    ("linux", "x86_64"): "ffmpeg-master-latest-linux64-gpl.tar.xz",
    ("linux", "aarch64"): "ffmpeg-master-latest-linuxarm64-gpl.tar.xz",
    ("windows", "amd64"): "ffmpeg-master-latest-win64-gpl.zip",
}
ENCODERS = {
    "libmp3lame": "mp3",
    "libvorbis": "ogg",
    "flac": "flac",
    "aac": "m4a, mp4 and mov",
    "libopus": "opus and webm",
    "libx264": "mp4 and mov",
    "libvpx-vp9": "webm",
    "libwebp": "webp",
}
SUFFIX = ".exe" if os.name == "nt" else ""
HOMEBREW_FOLDERS = ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin")


@dataclass(frozen=True)
class Tools:
    ffmpeg: Path
    ffprobe: Path

    @property
    def folder(self):
        return self.ffmpeg.parent


def private_folder():
    return config.data_folder() / "bin"


def locate():
    folders = [private_folder()]
    if sys.platform == "darwin":
        folders += [Path(folder) for folder in HOMEBREW_FOLDERS]
    for folder in folders:
        tools = Tools(folder / f"ffmpeg{SUFFIX}", folder / f"ffprobe{SUFFIX}")
        if tools.ffmpeg.is_file() and tools.ffprobe.is_file():
            return tools
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    return Tools(Path(ffmpeg), Path(ffprobe)) if ffmpeg and ffprobe else None


def require():
    tools = locate()
    if tools is None:
        raise AppError("ffmpeg isn't installed. Run: media-manager doctor --fix")
    return tools


def missing_encoders(tools):
    try:
        result = subprocess.run(
            [tools.ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
        )
    except OSError:
        return list(ENCODERS)
    available = {parts[1] for line in result.stdout.splitlines() if len(parts := line.split()) > 1}
    return [name for name in ENCODERS if name not in available]


@dataclass(frozen=True)
class Media:
    audio_codecs: tuple
    audio_depth: int
    video_codec: str | None
    pixel_format: str
    height: int
    width: int
    duration: float
    container: str
    cover: int | None
    is_image: bool
    is_heic: bool
    has_subtitles: bool

    @property
    def audio_codec(self):
        return self.audio_codecs[0] if self.audio_codecs else None


def probe(tools, path):
    result = subprocess.run(
        [tools.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
    )
    try:
        data = json.loads(result.stdout)
    except ValueError:
        data = {}
    streams = {"audio": [], "video": [], "subtitle": [], "cover": []}
    for stream in data.get("streams", []):
        kind = "cover" if stream.get("disposition", {}).get("attached_pic") else stream.get("codec_type")
        streams.get(kind, []).append(stream)
    details = data.get("format", {})
    container = details.get("format_name", "")
    brand = details.get("tags", {}).get("major_brand", "").strip()
    video = streams["video"][0] if streams["video"] else {}
    audio = streams["audio"][0] if streams["audio"] else {}
    covers = [stream["index"] for stream in streams["cover"] if stream.get("codec_name") in ("mjpeg", "png")]
    return Media(
        audio_codecs=tuple(stream.get("codec_name", "unknown") for stream in streams["audio"]),
        audio_depth=int(_number(audio.get("bits_per_raw_sample")) or _number(audio.get("bits_per_sample"))),
        video_codec=video.get("codec_name", "unknown") if video else None,
        pixel_format=video.get("pix_fmt", ""),
        height=video.get("height", 0),
        width=video.get("width", 0),
        duration=_number(details.get("duration")),
        container=container,
        cover=covers[0] if covers else None,
        is_image=container == "image2" or container.endswith("_pipe") or brand == "avif",
        is_heic=brand in ("heic", "heix", "mif1", "msf1"),
        has_subtitles=bool(streams["subtitle"]),
    )


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


def run(tools, arguments, duration=0, on_progress=None):
    command = [tools.ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-nostats"]
    command += ["-progress", "pipe:1", *arguments]
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, text=True, errors="replace",
        )
        try:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration and on_progress:
                    on_progress(int(value) / 1_000_000 / duration)
            process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
        if process.returncode:
            log.seek(0)
            lines = log.read().decode("utf-8", "replace").strip().splitlines()
            reason = lines[-1] if lines else f"exit code {process.returncode}"
            if any("Unknown encoder" in line for line in lines):
                reason = "your ffmpeg can't write this format. Run: media-manager doctor --fix"
            raise AppError(f"Conversion failed: {reason}")


def install(console):
    if sys.platform == "darwin":
        _install_with_homebrew(console)
    else:
        _install_private_copy(console)


def _install_with_homebrew(console):
    brew = shutil.which("brew")
    if brew is None:
        raise AppError("ffmpeg comes from Homebrew on macOS. Install it from https://brew.sh and try again.")
    console.say("Installing ffmpeg with Homebrew")
    if subprocess.run([brew, "install", "ffmpeg-full"]).returncode:
        raise AppError("Homebrew couldn't install ffmpeg-full.")


def _install_private_copy(console):
    system, machine = platform.system().lower(), platform.machine().lower()
    package = PACKAGES.get((system, machine))
    if package is None:
        raise AppError(f"There's no ready-made ffmpeg for {system} {machine}. Install ffmpeg yourself and try again.")
    destination = private_folder()
    try:
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix="ffmpeg-") as folder:
            archive = Path(folder) / package
            _download(package, archive, console)
            console.progress("Unpacking ffmpeg")
            tools = _unpack(archive, Path(folder))
            if missing_encoders(tools):
                raise AppError("The downloaded ffmpeg doesn't run on this system. Install ffmpeg yourself instead.")
            for program in (tools.ffmpeg, tools.ffprobe):
                program.replace(destination / program.name)
    except OSError as error:
        raise AppError(f"Couldn't install ffmpeg: {error.strerror or error}") from error
    console.say(f"Installed ffmpeg in {destination}")


def _open(name):
    request = urllib.request.Request(f"{BUILDS}/{name}", headers={"User-Agent": f"media-manager/{__version__}"})
    context = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(request, timeout=60, context=context)


def _download(package, archive, console):
    with _open("checksums.sha256") as response:
        listing = response.read().decode("utf-8")
    expected = {parts[1].lstrip("*"): parts[0] for line in listing.splitlines() if len(parts := line.split()) == 2}
    if package not in expected:
        raise AppError("Couldn't verify the ffmpeg download. Try again later.")
    digest = hashlib.sha256()
    with _open(package) as response, archive.open("wb") as output:
        total = int(response.headers.get("Content-Length") or 0)
        console.say(f"Downloading ffmpeg ({readable_size(total)})" if total else "Downloading ffmpeg")
        received = 0
        while chunk := response.read(1 << 18):
            output.write(chunk)
            digest.update(chunk)
            received += len(chunk)
            console.progress("Downloading ffmpeg", received / total if total else None, readable_size(received))
    if digest.hexdigest() != expected[package].lower():
        raise AppError("The ffmpeg download didn't match its checksum. Try again.")


def _unpack(archive, folder):
    wanted = {f"ffmpeg{SUFFIX}", f"ffprobe{SUFFIX}"}
    found = set()
    for name, source in _archive_files(archive):
        if name in wanted and name not in found:
            with (folder / name).open("wb") as output:
                shutil.copyfileobj(source, output)
            (folder / name).chmod(0o755)
            found.add(name)
    if found != wanted:
        raise AppError("The ffmpeg download is missing files. Try again later.")
    return Tools(folder / f"ffmpeg{SUFFIX}", folder / f"ffprobe{SUFFIX}")


def _archive_files(archive):
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as package:
            for item in package.infolist():
                if not item.is_dir():
                    with package.open(item) as source:
                        yield item.filename.rsplit("/", 1)[-1], source
    else:
        with tarfile.open(archive, "r|xz") as package:
            for item in package:
                if item.isfile():
                    yield item.name.rsplit("/", 1)[-1], package.extractfile(item)
