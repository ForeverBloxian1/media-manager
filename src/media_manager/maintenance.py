import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, config, ffmpeg
from .errors import AppError

TOOL_NAME = "media-manager"


def _uv():
    if not (Path(sys.prefix) / "uv-receipt.toml").is_file():
        raise AppError("This copy wasn't set up by the installer, so manage it with whatever you installed it with.")
    found = shutil.which("uv")
    if found:
        return found
    name = "uv.exe" if os.name == "nt" else "uv"
    for folder in (".local/bin", ".cargo/bin"):
        candidate = Path.home() / folder / name
        if candidate.is_file():
            return str(candidate)
    raise AppError("Can't find uv, which the installer uses. Run the installer again.")


def _run_uv(console, action, *arguments):
    command = [_uv(), "tool", action, *arguments, TOOL_NAME]
    if os.name == "nt":
        console.say("Windows can't change a program while it's running. Paste this to finish:")
        console.say(f"  {subprocess.list2cmdline(['uv', *command[1:]])}")
        return False
    if subprocess.run(command).returncode:
        raise AppError(f"uv couldn't {action} {TOOL_NAME}.")
    return True


def update(console):
    if _run_uv(console, "upgrade", "--reinstall"):
        console.success("media-manager is up to date.")


def uninstall(console, confirmed=False):
    _uv()
    if not confirmed:
        console.say("This removes media-manager, its settings and its copy of ffmpeg.")
        console.say("Your downloaded files stay where they are.")
        try:
            answer = input("Continue? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            console.say("Nothing was removed.")
            return
    shutil.rmtree(ffmpeg.private_folder(), ignore_errors=True)
    config.config_file().unlink(missing_ok=True)
    for folder in {config.data_folder(), config.config_folder()}:
        try:
            folder.rmdir()
        except OSError:
            pass
    if _run_uv(console, "uninstall"):
        console.success("media-manager was removed.")


def doctor(console, fix=False):
    problems = _find_problems()
    if fix and problems["ffmpeg"]:
        ffmpeg.install(console)
        problems = _find_problems()
    tools = ffmpeg.locate()
    console.say(f"media-manager  {__version__}")
    console.say(f"Python            {sys.version.split()[0]}")
    console.say(f"yt-dlp            {_yt_dlp_version()}")
    console.say(f"ffmpeg            {tools.ffmpeg if tools else 'not found'}")
    console.say(f"JavaScript        {problems['runtime'] or 'ready'}")
    if problems["ffmpeg"]:
        console.note(f"{problems['ffmpeg']} Run: media-manager doctor --fix")
    if problems["runtime"]:
        console.note("Some YouTube downloads may fail. Run: media-manager update")
    if not any(problems.values()):
        console.success("Everything works.")
    return not any(problems.values())


def _find_problems():
    tools = ffmpeg.locate()
    problem = None
    if tools is None:
        problem = "ffmpeg is needed to convert files."
    elif missing := ffmpeg.missing_encoders(tools):
        broken = ", ".join(dict.fromkeys(ffmpeg.ENCODERS[name] for name in missing))
        problem = f"This ffmpeg can't write {broken}."
    return {"ffmpeg": problem, "runtime": _runtime_problem()}


def _runtime_problem():
    try:
        import deno

        result = subprocess.run([deno.find_deno_bin(), "--version"], capture_output=True, stdin=subprocess.DEVNULL)
    except (ImportError, OSError):
        return "not found"
    return "not working" if result.returncode else None


def _yt_dlp_version():
    from yt_dlp.version import __version__ as version

    return version
