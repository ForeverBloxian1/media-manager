from dataclasses import dataclass

from .errors import UsageError

ANY = None
FULL_HD = 1080
H264_ENCODER = ("-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p")
VP9_ENCODER = (
    "-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-pix_fmt", "yuv420p",
    "-deadline", "good", "-cpu-used", "4", "-row-mt", "1",
)
SEPARATE_OR_SINGLE = "bv*+ba/b/bv*"
LOSSLESS_CODECS = {"flac", "alac"}


@dataclass(frozen=True)
class Format:
    name: str
    kind: str
    description: str
    audio_codecs: frozenset | None = frozenset()
    audio_encoder: str = ""
    audio_quality: tuple = ()
    lossless: bool = False
    video_codecs: frozenset | None = frozenset()
    video_encoder: tuple = ()
    selector: str = "ba/b"
    sort: tuple = ()
    prefers_h264: bool = False
    keeps_cover: bool = False
    extra: tuple = ()

    @property
    def is_video(self):
        return self.kind == "video"

    @property
    def is_image(self):
        return self.kind == "image"


ALL = (
    Format(
        "mp3", "audio", "plays everywhere", frozenset({"mp3"}), "libmp3lame", ("-q:a", "0"),
        keeps_cover=True, extra=("-id3v2_version", "3"),
    ),
    Format("ogg", "audio", "Ogg Vorbis, common in games", frozenset({"vorbis"}), "libvorbis", ("-q:a", "7")),
    Format(
        "wav", "audio", "uncompressed, large files", frozenset({"pcm_s16le", "pcm_s24le"}), "pcm_s16le", lossless=True,
    ),
    Format("flac", "audio", "lossless, compressed", frozenset({"flac"}), "flac", lossless=True, keeps_cover=True),
    Format(
        "m4a", "audio", "AAC, good for Apple devices", frozenset({"aac", "alac"}), "aac", ("-b:a", "192k"),
        sort=("lang", "acodec:aac"), keeps_cover=True, extra=("-movflags", "+faststart"),
    ),
    Format(
        "opus", "audio", "small files, high quality", frozenset({"opus"}), "libopus", ("-b:a", "160k"),
        selector="ba[acodec^=opus]/ba/b",
    ),
    Format(
        "mp4", "video", "plays everywhere", frozenset({"aac", "mp3", "ac3", "eac3", "alac"}), "aac", ("-b:a", "192k"),
        video_codecs=frozenset({"h264", "hevc", "vp9", "av1", "mpeg4"}), video_encoder=H264_ENCODER,
        selector=SEPARATE_OR_SINGLE, prefers_h264=True, extra=("-movflags", "+faststart"),
    ),
    Format(
        "mov", "video", "for Apple and editing apps", frozenset({"aac", "mp3", "ac3", "alac", "pcm_s16le"}), "aac",
        ("-b:a", "192k"), video_codecs=frozenset({"h264", "hevc", "mpeg4", "prores"}), video_encoder=H264_ENCODER,
        selector=SEPARATE_OR_SINGLE, prefers_h264=True, extra=("-movflags", "+faststart"),
    ),
    Format(
        "mkv", "video", "keeps the original quality", ANY, "aac", ("-b:a", "192k"),
        video_codecs=ANY, video_encoder=H264_ENCODER, selector=SEPARATE_OR_SINGLE,
    ),
    Format(
        "webm", "video", "for the web", frozenset({"opus", "vorbis"}), "libopus", ("-b:a", "160k"),
        video_codecs=frozenset({"vp8", "vp9", "av1"}), video_encoder=VP9_ENCODER,
        selector="bv*[vcodec~='^(vp0?[89]|av01)']+ba[acodec^=opus]/" + SEPARATE_OR_SINGLE,
    ),
    Format("jpg", "image", "small photos"),
    Format("png", "image", "lossless, keeps transparency"),
    Format("webp", "image", "small images for the web"),
    Format("gif", "image", "short animations, from videos too"),
)
BY_NAME = {fmt.name: fmt for fmt in ALL}
ALIASES = {"aac": "m4a", "vorbis": "ogg", "matroska": "mkv", "jpeg": "jpg"}
HEIGHTS = {"2k": 1440, "4k": 2160, "8k": 4320}


def find(name):
    key = name.lower().lstrip(".")
    return BY_NAME.get(ALIASES.get(key, key))


def names(*kinds):
    return [fmt.name for fmt in ALL if fmt.kind in kinds]


def find_download(name):
    fmt = find(name)
    options = ", ".join(names("audio", "video"))
    if fmt is None:
        raise UsageError(f"'{name}' isn't a format. Formats: {options}.")
    if fmt.is_image:
        raise UsageError(f"Downloads can't be saved as {fmt.name}. Formats: {options}.")
    return fmt


def parse_quality(text, fmt):
    if text is None:
        return None
    value = text.strip().lower()
    if value == "best":
        return "best"
    if fmt.is_video or fmt.name == "gif":
        number = HEIGHTS.get(value) or _number(value.removesuffix("p"))
        if number is None or not 100 <= number <= 4320:
            raise UsageError(f"'{text}' isn't a video quality. Try 480, 720, 1080, 4k or best.")
        return number
    if fmt.is_image:
        number = _number(value.removesuffix("%"))
        if number is None or not 1 <= number <= 100:
            raise UsageError(f"'{text}' isn't an image quality. Use a number from 1 to 100, or best.")
        return number
    number = _number(value.removesuffix("kbps").removesuffix("k"))
    if number is None or not 32 <= number <= 320:
        raise UsageError(f"'{text}' isn't an audio quality. Use a bitrate from 32 to 320, or best.")
    return number


def _number(text):
    return int(text) if text.isascii() and text.isdigit() else None


def ignores_quality(fmt, quality):
    return isinstance(quality, int) and (fmt.lossless or fmt.name == "png")


def keeps_original_video(fmt, quality):
    return not fmt.prefers_h264 or quality == "best" or (quality or 0) > FULL_HD


def sort_order(fmt, quality):
    if not fmt.is_video:
        return list(fmt.sort)
    codecs = ["vcodec:h264", "fps", "acodec:aac"] if fmt.prefers_h264 else []
    if quality == "best":
        return ["lang", "res", *codecs]
    height = quality or (FULL_HD if fmt.prefers_h264 else None)
    return ["lang", f"res:{height}", *codecs] if height else []
