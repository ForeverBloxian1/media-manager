import argparse
import glob
import os
import signal
import sys
from pathlib import Path

from . import __version__, config, formats
from .console import Console, prepare_streams
from .errors import AppError, UsageError

HELP = """Download video and audio from links, and convert media files.

Downloads work with YouTube, TikTok, X, Instagram, SoundCloud, Twitch and many
other sites, and with direct links to media files.

Usage:
  media-manager LINK [LINK ...] [FORMAT] [options]
  media-manager convert FILE [FILE ...] FORMAT [options]

Examples:
  media-manager "https://www.youtube.com/watch?v=..." mp3
  media-manager "https://soundcloud.com/..." ogg --to ~/Desktop
  media-manager convert song.wav mp3
  media-manager convert clip.mov clip.mp4

Options:
  -q, --quality VALUE   video: 480, 720, 1080, 4k or best
                        audio: bitrate from 32 to 320, or best
                        images: 1 to 100, or best
  -t, --to FOLDER       save here just this once
  -h, --help            show this help
  --version             show the version

Download options:
  -p, --playlist        download every item in a playlist
  -b, --browser NAME    use your sign-in from firefox, chrome, edge, brave...
                        for sites that need an account
  -v, --verbose         show everything that happens

Commands:
  convert FILE FORMAT   convert a file and save it next to the original
  folder                show where downloads are saved
  folder PATH           save all downloads in PATH
  folder audio PATH     save audio in PATH
  folder video PATH     save video in PATH
  folder reset          go back to the Downloads folder
  default [FORMAT]      show or change the default download format
  formats               list the formats
  config                show the settings
  update                update media-manager
  doctor [--fix]        check that everything works
  uninstall             remove media-manager

Put links in quotes so your terminal doesn't trip over characters like & and ?."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message[:1].upper() + message[1:])


def main(arguments=None):
    prepare_streams()
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    arguments = sys.argv[1:] if arguments is None else arguments
    console = Console()
    try:
        return dispatch(arguments, console)
    except UsageError as error:
        console.error(str(error))
        print("Run media-manager --help to see how it works.", file=sys.stderr)
        return 2
    except AppError as error:
        console.error(str(error))
        return 1
    except KeyboardInterrupt:
        console.clear()
        print("Cancelled.", file=sys.stderr)
        return 130


def dispatch(arguments, console):
    if not arguments or arguments[0] in ("help", "-h", "--help"):
        console.say(HELP)
        return 0
    if arguments[0] in ("version", "--version"):
        console.say(f"media-manager {__version__}")
        return 0
    command = COMMANDS.get(arguments[0])
    if command:
        return command(arguments[1:], console) or 0
    return download(arguments, console)


def item_parser():
    parser = Parser(add_help=False)
    parser.add_argument("items", nargs="*")
    parser.add_argument("-q", "--quality")
    parser.add_argument("-t", "--to")
    parser.add_argument("-h", "--help", action="store_true")
    return parser


def download(arguments, console):
    parser = item_parser()
    parser.add_argument("-p", "--playlist", action="store_true")
    parser.add_argument("-b", "--browser")
    parser.add_argument("-v", "--verbose", action="store_true")
    options = parser.parse_intermixed_args(arguments)
    if options.help:
        console.say(HELP)
        return 0

    links, chosen = sort_items(options.items)
    settings = config.load()
    fmt = chosen or formats.find(settings.default_format)
    quality = formats.parse_quality(options.quality, fmt)
    warn_about_quality(fmt, quality, console)
    folder = config.usable_folder(options.to if options.to is not None else settings.folder_for(fmt))

    from . import ffmpeg
    from .downloader import Download, known_browser

    browser = known_browser(options.browser) if options.browser is not None else None
    tools = ffmpeg.require()
    console.verbose = options.verbose
    failed = False
    for link in links:
        job = Download(link, fmt, folder, tools, console, quality, options.playlist, browser)
        try:
            job.run()
        except AppError as error:
            console.error(f"{link}\n{error}" if len(links) > 1 else str(error))
            failed = True
        if job.in_playlist:
            console.say(f"Downloaded {len(job.saved)}, failed {job.failed}.")
        failed = failed or job.failed > 0
    return 1 if failed else 0


def warn_about_quality(fmt, quality, console):
    if formats.ignores_quality(fmt, quality):
        console.note(f"{fmt.name} is always full quality, so --quality is ignored.")


def sort_items(items):
    links, chosen = [], []
    for item in items:
        if formats.find(item):
            chosen.append(formats.find_download(item))
        elif Path(item).is_file():
            raise UsageError(f"'{item}' is a file on this computer. To convert it, run media-manager convert.")
        elif link := as_link(item):
            links.append(link)
        else:
            options = ", ".join(formats.names("audio", "video"))
            raise UsageError(f"'{item}' isn't a link or a format. Formats: {options}.")
    if len(chosen) > 1:
        raise UsageError("Pick one format at a time.")
    if not links:
        raise UsageError("Add a link to download.")
    return links, chosen[0] if chosen else None


def as_link(text):
    if text.lower().startswith(("http://", "https://")):
        return text
    host = text.split("/", 1)[0]
    if "://" not in text and "/" in text and "." in host.strip(".") and " " not in text:
        return f"https://{text}"
    return None


def convert_command(arguments, console):
    options = item_parser().parse_intermixed_args(arguments)
    if options.help:
        console.say(HELP)
        return 0

    sources, fmt, output = sort_files(options.items)
    quality = formats.parse_quality(options.quality, fmt)
    warn_about_quality(fmt, quality, console)
    folder = config.usable_folder(options.to) if options.to is not None else None
    if output and folder is None:
        folder = config.usable_folder(output.parent)

    from . import converter, ffmpeg

    tools = ffmpeg.require()
    failed = False
    for source in sources:
        console.title(source.name)
        try:
            check_source(source)
            target = folder or config.usable_folder(source.parent)
            stem = output.stem if output else source.stem
            converter.convert(source, fmt, target, stem, tools, console, quality)
        except AppError as error:
            console.error(str(error))
            failed = True
    return 1 if failed else 0


def sort_files(items):
    chosen = [item for item in items if formats.find(item)]
    files = [item for item in items if not formats.find(item)]
    if len(chosen) > 1:
        raise UsageError("Pick one format at a time.")
    if chosen and files:
        return expand(files), formats.find(chosen[0]), None
    if len(files) < 2:
        raise UsageError("Add a file and a format, like: media-manager convert song.wav mp3")
    output = Path(files.pop()).expanduser()
    fmt = formats.find(output.suffix) if output.suffix else None
    if fmt is None:
        options = ", ".join(formats.names("audio", "video", "image"))
        raise UsageError(f"'{output}' isn't a format. Formats: {options}.")
    if output.is_file():
        raise UsageError(f"'{output}' already exists. Pick another name, or end with a format like {fmt.name}.")
    sources = expand(files)
    if len(sources) > 1:
        raise UsageError("To convert several files, end with a format like mp3 instead of a file name.")
    return sources, fmt, output


def expand(items):
    files = []
    for item in items:
        path = Path(item).expanduser()
        matches = sorted(glob.glob(str(path))) if not path.exists() else []
        files += [Path(match) for match in matches] or [path]
    return [Path(os.path.abspath(path)) for path in files]


def check_source(source):
    if source.is_dir():
        raise AppError(f"{source} is a folder. Pick the files inside it instead.")
    if not source.is_file():
        raise AppError(f"Can't find {source}")


def folder_command(arguments, console):
    settings = config.load()
    if not arguments:
        return show_folders(settings, console)
    if arguments == ["reset"]:
        fresh = config.defaults()
        settings.audio_folder, settings.video_folder = fresh.audio_folder, fresh.video_folder
    elif arguments[0] in ("audio", "video"):
        if len(arguments) == 1:
            console.say(str(getattr(settings, f"{arguments[0]}_folder")))
            return 0
        setattr(settings, f"{arguments[0]}_folder", config.usable_folder(one_path(arguments[1:])))
    else:
        settings.audio_folder = settings.video_folder = config.usable_folder(one_path(arguments))
    config.save(settings)
    return show_folders(settings, console)


def one_path(arguments):
    if len(arguments) > 1:
        raise UsageError(f'Put folders with spaces in quotes, like "{" ".join(arguments)}".')
    if not arguments[0].strip():
        raise UsageError("Add a folder.")
    return arguments[0]


def show_folders(settings, console):
    console.say(f"Audio  {settings.audio_folder}")
    console.say(f"Video  {settings.video_folder}")
    return 0


def default_command(arguments, console):
    settings = config.load()
    if len(arguments) > 1:
        raise UsageError("Pick one format.")
    if arguments:
        settings.default_format = formats.find_download(arguments[0]).name
        config.save(settings)
    console.say(f"Default format  {settings.default_format}")
    return 0


def formats_command(arguments, console):
    no_more(arguments)
    for kind, heading in (("audio", "Audio"), ("video", "Video"), ("image", "Images (converting only)")):
        console.title(heading)
        for name in formats.names(kind):
            console.say(f"  {name:<6}{formats.find(name).description}")
    return 0


def config_command(arguments, console):
    no_more(arguments)
    settings = config.load()
    console.say(f"Audio folder    {settings.audio_folder}")
    console.say(f"Video folder    {settings.video_folder}")
    console.say(f"Default format  {settings.default_format}")
    console.say(f"Settings file   {config.config_file()}")
    return 0


def update_command(arguments, console):
    from . import maintenance

    no_more(arguments)
    maintenance.update(console)


def doctor_command(arguments, console):
    from . import maintenance

    no_more(arguments, "--fix")
    return 0 if maintenance.doctor(console, fix="--fix" in arguments) else 1


def uninstall_command(arguments, console):
    from . import maintenance

    no_more(arguments, "--yes")
    maintenance.uninstall(console, confirmed="--yes" in arguments)


def no_more(arguments, *allowed):
    for argument in arguments:
        if argument not in allowed:
            raise UsageError(f"'{argument}' isn't an option for this command.")


COMMANDS = {
    "convert": convert_command,
    "folder": folder_command,
    "default": default_command,
    "formats": formats_command,
    "config": config_command,
    "update": update_command,
    "doctor": doctor_command,
    "uninstall": uninstall_command,
}
