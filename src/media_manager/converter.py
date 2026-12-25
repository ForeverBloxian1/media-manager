import tempfile
from pathlib import Path

from . import ffmpeg, formats
from .console import readable_size
from .errors import AppError

EVEN_SIZE = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
WHITE_BACKGROUND = "[0:v:0]format=rgba,split[a][b];[a]drawbox=c=white@1:replace=1:t=fill[c];[c][b]overlay=format=auto"
GIF_HEIGHT = 480
COMMON_PIXELS = {"yuv420p", "yuvj420p"}


def shrink(height):
    return f"scale='if(lt(iw,ih),min(iw,{height}),-2)':'if(lt(iw,ih),-2,min(ih,{height}))'"


def plan(media, fmt, quality=None, local=False):
    if fmt.is_image:
        return image_plan(media, fmt, quality)
    if media.is_image:
        raise AppError(f"That's an image, so it can't become {fmt.name}. Pick jpg, png, webp or gif instead.")
    if fmt.is_video:
        return video_plan(media, fmt, quality, local)
    return audio_plan(media, fmt, quality, local)


def audio_plan(media, fmt, quality, local):
    if media.audio_codec is None:
        raise AppError("That has no sound, so there's no audio to save.")
    arguments, encoding = audio_arguments(media, fmt, quality)
    arguments = ["-map", "0:a:0", *arguments]
    if local and fmt.keeps_cover and media.cover is not None:
        arguments += ["-map", f"0:{media.cover}", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
    return arguments, encoding


def video_plan(media, fmt, quality, local):
    if media.video_codec is None:
        raise AppError("That only has audio. Pick an audio format like mp3 instead.")
    supported = fmt.video_codecs is None or media.video_codec in fmt.video_codecs
    keeps_original = quality == "best" if local else formats.keeps_original_video(fmt, quality)
    if fmt.name == "mp4" and not keeps_original:
        supported = media.video_codec == "h264" and media.pixel_format in COMMON_PIXELS
    resizing = local and isinstance(quality, int) and quality < min(media.width, media.height)
    encoding = resizing or not supported
    arguments = ["-map", "0:v:0"]
    if encoding:
        filters = [shrink(quality)] if resizing else []
        arguments += [*fmt.video_encoder, "-vf", ",".join([*filters, EVEN_SIZE])]
    else:
        arguments += ["-c:v", "copy"]
        if media.video_codec == "hevc" and fmt.name in ("mp4", "mov"):
            arguments += ["-tag:v", "hvc1"]
    if media.audio_codec:
        audio, _ = audio_arguments(media, fmt, None)
        arguments += ["-map", "0:a" if local else "0:a:0", *audio]
    return arguments, encoding


def audio_arguments(media, fmt, quality):
    bitrate = quality if isinstance(quality, int) and not fmt.lossless else None
    supported = fmt.audio_codecs is None or set(media.audio_codecs) <= fmt.audio_codecs
    if supported and bitrate is None:
        return ["-c:a", "copy"], False
    codec = media.audio_codec
    lossless = codec in formats.LOSSLESS_CODECS or codec.startswith("pcm")
    encoder = fmt.audio_encoder
    if fmt.name == "wav" and lossless and media.audio_depth > 16:
        encoder = "pcm_s24le"
    arguments = ["-c:a", encoder]
    if bitrate:
        arguments += ["-b:a", f"{bitrate}k"]
    else:
        arguments += fmt.audio_quality
    if fmt.name == "flac" and not lossless:
        arguments += ["-sample_fmt", "s16"]
    return arguments, True


def image_plan(media, fmt, quality):
    if media.video_codec is None:
        raise AppError(f"That only has audio, so it can't become {fmt.name}.")
    animated = not media.is_image
    if fmt.name == "gif":
        filters = []
        if animated and media.video_codec != "gif":
            filters.append("fps='min(15,source_fps)'")
        if animated and quality != "best":
            filters.append(shrink(quality or GIF_HEIGHT))
        filters = ",".join([*filters, "split[a][b]"])
        graph = f"[0:v:0]{filters};[a]palettegen[p];[b][p]paletteuse=dither=sierra2_4a"
        return ["-filter_complex", graph, "-an"], True
    if animated and media.video_codec != "gif":
        raise AppError(f"That's a video, so it can't become {fmt.name}. Pick a video format, an audio format or gif.")
    single = ["-frames:v", "1", "-update", "1", "-an"]
    if fmt.name == "png":
        return ["-map", "0:v:0", "-c:v", "png", *single], True
    if fmt.name == "webp":
        level = 100 if quality == "best" else quality or 90
        return ["-map", "0:v:0", "-c:v", "libwebp", "-quality", str(level), *single], True
    level = 100 if quality == "best" else quality or 95
    scale = round(2 + (100 - level) * 29 / 99)
    encoder = ["-c:v", "mjpeg", "-pix_fmt", "yuvj420p", "-q:v", str(scale)]
    return ["-filter_complex", WHITE_BACKGROUND, *encoder, *single], True


def convert(source, fmt, folder, stem, tools, console, quality=None):
    media = ffmpeg.probe(tools, source)
    if media.audio_codec is None and media.video_codec is None:
        raise AppError("That isn't a media file that can be converted.")
    if media.is_heic:
        raise AppError("HEIC photos aren't supported yet.")
    arguments, encoding = plan(media, fmt, quality, local=True)
    if media.container == "ogg":
        arguments = [*arguments, "-map_metadata", "0:s:a:0"]
    label = f"Converting to {fmt.name}" if encoding else f"Saving as {fmt.name}"
    console.progress(label)
    try:
        with tempfile.TemporaryDirectory(dir=folder, prefix=".media-manager-") as workspace:
            output = Path(workspace) / f"finished.{fmt.name}"
            ffmpeg.run(
                tools, ["-i", source, *arguments, *fmt.extra, output], media.duration,
                lambda fraction: console.progress(label, fraction),
            )
            final = place(output, folder, stem, fmt.name)
    except OSError as error:
        raise AppError(f"Can't save files in {folder}: {error.strerror or error}") from error
    finally:
        console.clear()
    if media.video_codec == "gif" and fmt.is_image and fmt.name != "gif" and media.duration > 0.2:
        console.note("Only the first frame of the animation was kept.")
    if media.has_subtitles and fmt.is_video:
        console.note("Subtitles weren't kept.")
    console.success(f"Saved {final} ({readable_size(final.stat().st_size)})")
    return final


def place(source, folder, stem, extension):
    number = 1
    while True:
        suffix = "" if number == 1 else f" ({number})"
        target = folder / f"{stem}{suffix}.{extension}"
        try:
            target.open("x").close()
            break
        except FileExistsError:
            number += 1
    try:
        source.replace(target)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target
