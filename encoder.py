import os
import subprocess
from collections.abc import Callable, Iterator, Sequence
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

import imageio_ffmpeg
from PIL import Image, ImageOps


INPUT_FORMATS = ("JPEG", "BMP", "PNG")


def frame_period(value: str, mode: str, count: int, output_format: str) -> Fraction:
    if not count:
        raise ValueError("Add at least one image.")
    try:
        amount = Fraction(value.strip())
    except (ValueError, ZeroDivisionError) as error:
        raise ValueError("Enter a positive number for timing.") from error
    if amount <= 0:
        raise ValueError("Enter a positive number for timing.")
    period = 1 / amount if mode == "fps" else amount / count
    gif = output_format == ".gif"
    max_fps = 50 if gif else 60
    max_seconds = Fraction(65535, 100) if gif else Fraction(3600)
    if period < Fraction(1, max_fps) or period * count > max_seconds:
        raise ValueError(
            f"Use at most {max_fps} images per second and {float(max_seconds):g} seconds total."
        )
    return period.limit_denominator(1_000_000)


def image_frame(path: Path, size: tuple[int, int]) -> Image.Image:
    try:
        with Image.open(path, formats=INPUT_FORMATS) as source:
            image = ImageOps.exif_transpose(source)
            if source.format == "PNG" and image.has_transparency_data:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "black")
                image.paste(rgba, mask=rgba.getchannel("A"))
            else:
                image = image.convert("RGB")
            return ImageOps.pad(image, size, Image.Resampling.LANCZOS, color="black")
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(f"Could not open JPEG, BMP, or PNG: {path.name}\n{error}") from error


def first_frame_size(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path, formats=INPUT_FORMATS) as source:
            width, height = source.size
            if source.getexif().get(274) in (5, 6, 7, 8):
                width, height = height, width
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(f"Could not open JPEG, BMP, or PNG: {path.name}\n{error}") from error
    return width, height


def output_sizes(
    original: tuple[int, int], video: bool, capped: bool
) -> Iterator[tuple[int, int]]:
    longest = min(1920, max(original))
    minimum = min(32, longest)
    alignment = 2 if video else 1
    previous = None
    while True:
        scale = Fraction(longest, max(original))
        width, height = (
            max(alignment, round(side * scale / alignment) * alignment) for side in original
        )
        if (width, height) != previous:
            yield width, height
            previous = width, height
        if not capped or longest == minimum:
            break
        longest = max(minimum, longest * 3 // 4)


def write_gif(
    paths: Sequence[Path], target: Path, size: tuple[int, int], period: Fraction, colors: int
) -> None:
    frames = [image_frame(path, size).quantize(colors=colors) for path in paths]
    delays = []
    previous = 0
    for index in range(1, len(frames) + 1):
        boundary = round(index * period * 100)
        delays.append((boundary - previous) * 10)
        previous = boundary
    frames[0].save(
        target, save_all=True, append_images=frames[1:], duration=delays,
        loop=0, optimize=False,
    )


def write_mp4(
    paths: Sequence[Path], target: Path, size: tuple[int, int], period: Fraction, crf: int
) -> None:
    # Repeat stills at a playback-friendly rate; use a rational input rate
    # so the repetition does not change the duration of a still.
    repeats = max(1, round(24 * period))
    rate = (repeats / period).limit_denominator(100_000)
    width, height = size
    args = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{width}x{height}",
        "-framerate", f"{rate.numerator}/{rate.denominator}", "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target),
    ]
    with TemporaryFile() as errors, subprocess.Popen(
        args, stdin=subprocess.PIPE, stderr=errors,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    ) as process:
        assert process.stdin is not None
        try:
            for path in paths:
                pixels = image_frame(path, size).tobytes()
                for _ in range(repeats):
                    process.stdin.write(pixels)
            process.stdin.close()
        except BrokenPipeError:
            if not process.stdin.closed:
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass  # The FFmpeg error is reported below.
            if process.wait() == 0:
                raise
        except BaseException:
            process.kill()
            raise
        if process.wait() != 0:
            errors.seek(0)
            detail = errors.read().decode(errors="replace").strip()
            raise RuntimeError(f"FFmpeg could not create the video:\n{detail or process.returncode}")


def export(
    paths: Sequence[Path], target: Path, period: Fraction, max_bytes: int | None = None,
    progress: Callable[[str], None] = print,
) -> int:
    if not paths:
        raise ValueError("Add at least one image.")
    suffix = target.suffix.lower()
    if suffix not in (".gif", ".mp4"):
        raise ValueError("Choose a GIF or MP4 output file.")
    if max_bytes is not None and max_bytes < 1:
        raise ValueError("The size cap must be at least one byte.")
    video = suffix == ".mp4"
    original = first_frame_size(paths[0])
    levels = (18, 30, 42, 51) if video else (256, 128, 64, 32, 16, 8)
    smallest = None
    with TemporaryDirectory(prefix=".gifmaker-", dir=target.parent) as temp:
        candidate = Path(temp) / f"export{suffix}"
        for size in output_sizes(original, video, max_bytes is not None):
            for quality in levels if max_bytes is not None else levels[:1]:
                setting = f"CRF {quality}" if video else f"{quality} colors"
                progress(f"Encoding {size[0]} x {size[1]} ({setting})...")
                if video:
                    write_mp4(paths, candidate, size, period, quality)
                else:
                    write_gif(paths, candidate, size, period, quality)
                size_bytes = candidate.stat().st_size
                smallest = size_bytes if smallest is None else min(smallest, size_bytes)
                if max_bytes is None or size_bytes <= max_bytes:
                    candidate.replace(target)
                    return size_bytes
    raise ValueError(
        f"Could not meet the {max_bytes:,}-byte cap without changing timing. "
        f"The smallest attempt was {smallest:,} bytes. Raise the cap and try again."
    )
