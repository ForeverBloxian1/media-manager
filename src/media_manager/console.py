import os
import shutil
import sys

RED = "31"
GREEN = "32"
YELLOW = "33"
CYAN = "36"
BOLD = "1"

BLOCKS = "\u2591\u2592\u2593\u2588"
PLAIN_BLOCKS = ".:=#"
BAR_WIDTH = 28
FADE_WIDTH = 8
DITHER = (0.125, 0.625, 0.375, 0.875)


def prepare_streams():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if os.name == "nt":
        os.system("")


def pick_blocks(encoding):
    try:
        BLOCKS.encode(encoding or "ascii")
    except (LookupError, UnicodeEncodeError):
        return PLAIN_BLOCKS
    return BLOCKS


def fading_bar(fraction, blocks=BLOCKS):
    edge = min(max(fraction, 0), 1) * (BAR_WIDTH + FADE_WIDTH)
    cells = []
    for cell in range(BAR_WIDTH):
        strength = min(max((edge - cell) / FADE_WIDTH, 0), 1) * (len(blocks) - 1)
        level = int(strength)
        if strength - level > DITHER[cell % len(DITHER)]:
            level += 1
        cells.append(blocks[level])
    return "".join(cells)


class Console:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.terminal = sys.stdout.isatty()
        self.color = self.terminal and "NO_COLOR" not in os.environ
        self.blocks = pick_blocks(sys.stdout.encoding)
        self.busy = False

    def paint(self, text, code):
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def say(self, text=""):
        self.clear()
        print(text, flush=True)

    def title(self, text):
        self.say(self.paint(text, BOLD))

    def success(self, text):
        self.say(self.paint(text, GREEN))

    def note(self, text):
        self.say(self.paint(text, YELLOW))

    def error(self, text):
        self.clear()
        label = self.paint("Error:", RED)
        print(f"{label} {text}", file=sys.stderr, flush=True)

    def progress(self, label, fraction=None, detail=""):
        if not self.terminal or self.verbose:
            return
        width = shutil.get_terminal_size().columns - 1
        start, bar, end = f"  {label}  ", "", detail
        if fraction is not None:
            bar = fading_bar(fraction, self.blocks)
            end = f"  {min(max(fraction, 0), 1):4.0%}  {detail}"
        if len(start) + len(bar) + 6 > width:
            bar = ""
        end = end[:max(width - len(start) - len(bar), 0)]
        print(f"\r\x1b[2K{start[:width]}{self.paint(bar, CYAN) if bar else ''}{end}", end="", flush=True)
        self.busy = True

    def clear(self):
        if self.busy:
            print("\r\x1b[2K", end="", flush=True)
            self.busy = False


def readable_size(count):
    for unit in ("B", "KB", "MB"):
        if count < 1024:
            return f"{count:.0f} {unit}" if unit == "B" else f"{count:.1f} {unit}"
        count /= 1024
    return f"{count:.1f} GB"


def readable_time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
