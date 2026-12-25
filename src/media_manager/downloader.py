import re
import tempfile
from itertools import islice
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.cookies import SUPPORTED_BROWSERS
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import LazyList, PagedList, PostProcessingError, YoutubeDLError, sanitize_filename

from . import converter, ffmpeg, formats
from .console import readable_size, readable_time
from .errors import AppError, UsageError

NOTHING_FOUND = "There's no video or audio that can be downloaded at that link."
UNREACHABLE = "Can't reach that site. Check the link and your internet connection."
REFUSED = (
    "The site refused the download (error 403). Run media-manager update, then try again.\n"
    "If the page needs an account, add --browser firefox (or yours)."
)
FRIENDLY_ERRORS = (
    ("unsupported url", NOTHING_FOUND),
    ("no video could be found", NOTHING_FOUND),
    ("no video formats found", NOTHING_FOUND),
    ("requested format is not available", "That link doesn't offer the kind of media you asked for."),
    ("drm", "That media is copy protected (DRM), so it can't be downloaded."),
    ("failed to resolve", UNREACHABLE),
    ("name or service not known", UNREACHABLE),
    ("getaddrinfo failed", UNREACHABLE),
    ("http error 404", "Nothing was found at that link (error 404)."),
    ("http error 403", REFUSED),
)
SIGN_IN_ERRORS = ("--cookies", "sign in to confirm", "logged-in", "login required", "log in for access")


def explain(message, browser=None):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(message))
    text = re.sub(r"^(ERROR:\s*|Postprocessing:\s*)+", "", text.strip())
    lowered = text.lower()
    if any(fragment in lowered for fragment in SIGN_IN_ERRORS):
        if browser:
            return f"The site still wants a sign-in. Open it in {browser}, sign in there and try again."
        return "The site wants you to be signed in. Sign in with your browser, then add --browser firefox (or yours)."
    for fragment, friendly in FRIENDLY_ERRORS:
        if fragment in lowered:
            return friendly
    outdated = "please report this issue" in lowered
    text = re.sub(r"^\[[^\]]+\]\s*(\S+:\s+)?", "", text)
    text = re.split(r";?\s*please report this issue", text, flags=re.IGNORECASE)[0].strip()
    text = re.split(r"\s*\(caused by ", text)[0]
    return f"{text}\nRun media-manager update, then try again." if outdated else text


def known_browser(name):
    browser = name.strip().lower()
    if browser not in SUPPORTED_BROWSERS:
        raise UsageError(f"'{name}' isn't a supported browser. Use one of: {', '.join(sorted(SUPPORTED_BROWSERS))}.")
    return browser


class Log:
    def __init__(self, download):
        self.download = download

    def debug(self, message):
        if self.download.console.verbose:
            self.download.console.say(message)

    info = warning = debug

    def error(self, message):
        if self.download.in_playlist:
            self.download.failed += 1
            self.download.console.error(explain(message, self.download.browser))
        elif self.download.console.verbose:
            self.download.console.say(message)


class Finish(PostProcessor):
    def __init__(self, download):
        super().__init__()
        self.download = download

    def run(self, information):
        try:
            self.download.finish(information)
        except AppError as error:
            raise PostProcessingError(str(error)) from error
        except OSError as error:
            raise PostProcessingError(f"Couldn't save the file: {error.strerror or error}") from error
        return [], information


class Download:
    def __init__(self, url, fmt, folder, tools, console, quality=None, playlist=False, browser=None):
        self.url = url
        self.fmt = fmt
        self.folder = folder
        self.tools = tools
        self.console = console
        self.quality = quality
        self.playlist = playlist
        self.browser = browser
        self.in_playlist = False
        self.saved = []
        self.failed = 0
        self.skipped = None

    def run(self):
        self.console.progress("Looking up the link")
        try:
            with tempfile.TemporaryDirectory(dir=self.folder, prefix=".media-manager-") as folder:
                self.workspace = Path(folder)
                with YoutubeDL(self.options()) as downloader:
                    downloader.add_post_processor(Finish(self), when="after_move")
                    self.fetch(downloader)
        except YoutubeDLError as error:
            raise AppError(explain(error, self.browser)) from error
        except OSError as error:
            raise AppError(f"Can't save files in {self.folder}: {error.strerror or error}") from error
        finally:
            self.console.clear()
        if not self.saved and not self.failed:
            raise AppError(self.skipped or NOTHING_FOUND)
        return self.saved

    def options(self):
        return {
            "format": self.fmt.selector,
            "format_sort": formats.sort_order(self.fmt, self.quality),
            "merge_output_format": "mkv",
            "paths": {"home": str(self.workspace)},
            "outtmpl": {"default": "%(title).150B.%(ext)s"},
            "ffmpeg_location": str(self.tools.folder),
            "noplaylist": not self.playlist,
            "cookiesfrombrowser": (self.browser,) if self.browser else None,
            "logger": Log(self),
            "verbose": self.console.verbose,
            "noprogress": True,
            "progress_hooks": [self.on_progress],
            "match_filter": self.check,
            "color": {"stdout": "no_color", "stderr": "no_color"},
            "retries": 10,
            "fragment_retries": 10,
            "extractor_retries": 3,
            "socket_timeout": 30,
            "concurrent_fragment_downloads": 4,
        }

    def fetch(self, downloader):
        result = downloader.extract_info(self.url, download=False, process=False)
        for _ in range(5):
            if not result or result.get("_type") != "url":
                break
            result = downloader.extract_info(
                result["url"], ie_key=result.get("ie_key"), download=False, process=False,
            )
        if not result:
            return
        if result.get("_type") == "playlist":
            self.open_playlist(downloader, result)
        downloader.process_ie_result(result, download=True)

    def open_playlist(self, downloader, result):
        entries = result.get("entries") or []
        if not isinstance(entries, (list, PagedList)):
            entries = LazyList(entries)
        result["entries"] = entries
        first = entries.getslice(0, 2) if isinstance(entries, PagedList) else list(islice(entries, 2))
        if len(first) < 2:
            return
        name = result.get("title") or "Playlist"
        if not self.playlist:
            raise AppError(f'That link is a playlist ("{name}"). Add --playlist to download everything in it.')
        self.in_playlist = True
        downloader.params["ignoreerrors"] = True
        self.folder = self.folder / (sanitize_filename(name)[:100].strip(" .") or "Playlist")
        self.folder.mkdir(exist_ok=True)
        self.console.say(f"Playlist: {name}")

    def check(self, information, *, incomplete=False):
        title = information.get("title") or information.get("id") or "Untitled"
        if information.get("is_live") or information.get("live_status") == "is_live":
            self.skipped = f'"{title}" is live right now. Try again when the stream has ended.'
            if self.in_playlist:
                self.console.note(self.skipped)
            return self.skipped
        if not incomplete:
            self.console.title(title)
        return None

    def on_progress(self, status):
        if status.get("status") != "downloading":
            return
        information = status.get("info_dict") or {}
        label = "Downloading"
        if information.get("vcodec") == "none":
            label = "Downloading audio"
        elif information.get("acodec") == "none":
            label = "Downloading video"
        received = status.get("downloaded_bytes") or 0
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        details = [readable_size(received)]
        if status.get("speed"):
            details.append(f"{readable_size(status['speed'])}/s")
        if status.get("eta"):
            details.append(f"{readable_time(status['eta'])} left")
        self.console.progress(label, received / total if total else None, "  ".join(details))

    def finish(self, information):
        source = Path(information["filepath"])
        media = ffmpeg.probe(self.tools, source)
        arguments, encoding = converter.plan(media, self.fmt, self.quality)
        output = self.workspace / f"finished.{self.fmt.name}"
        label = f"Converting to {self.fmt.name}" if encoding else "Finishing up"
        self.console.progress(label)
        ffmpeg.run(
            self.tools,
            ["-i", source, *arguments, *metadata(information), *self.fmt.extra, output],
            media.duration,
            lambda fraction: self.console.progress(label, fraction),
        )
        source.unlink(missing_ok=True)
        final = converter.place(output, self.folder, source.stem, self.fmt.name)
        self.saved.append(final)
        details = [readable_size(final.stat().st_size)]
        if self.fmt.is_video and media.height:
            details.insert(0, f"{min(media.height, media.width)}p")
        self.console.success(f"Saved {final} ({', '.join(details)})")


def metadata(information):
    artists = information.get("artists")
    values = {
        "title": information.get("track") or information.get("title"),
        "artist": ", ".join(artists) if artists else information.get("artist") or information.get("uploader"),
        "album": information.get("album"),
        "date": (information.get("upload_date") or "")[:4],
    }
    arguments = ["-map_metadata", "0", "-map_chapters", "-1"]
    for key, value in values.items():
        if value:
            arguments += ["-metadata", f"{key}={value}".replace("\0", "")]
    return arguments
