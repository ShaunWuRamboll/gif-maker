import random
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from PIL import Image, ImageSequence

from encoder import export, frame_period


class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.solid = [self.folder / "red.jpg", self.folder / "green.bmp", self.folder / "blue.jpg"]
        for path, color in zip(self.solid, ("red", "lime", "blue"), strict=True):
            Image.new("RGB", (95, 63), color).save(path)

    def test_gif_speed_preserves_order_and_rounds_total_duration(self) -> None:
        target = self.folder / "animation.gif"
        export(self.solid, target, frame_period("3", "fps", 3, ".gif"))
        with Image.open(target) as gif:
            self.assertEqual(gif.info["loop"], 0)
            delays, channels = [], []
            for frame in ImageSequence.Iterator(gif):
                delays.append(frame.info["duration"])
                rgb = frame.convert("RGB").getpixel((40, 30))
                channels.append(max(range(3), key=lambda index: rgb[index]))
            self.assertEqual(delays, [330, 340, 330])
            self.assertEqual(channels, [0, 1, 2])

    def test_mp4_duration_order_and_odd_input_dimensions(self) -> None:
        target = self.folder / "video.mp4"
        png = self.folder / "red.png"
        Image.new("RGB", (95, 63), "red").save(png)
        export([png, *self.solid[1:]], target, frame_period("1.37", "duration", 3, ".mp4"))
        frames = imageio_ffmpeg.read_frames(str(target))
        self.addCleanup(frames.close)
        metadata = next(frames)
        self.assertEqual(metadata["codec"], "h264")
        self.assertEqual(metadata["size"], (96, 64))
        self.assertAlmostEqual(metadata["duration"], 1.37, places=2)
        channels = []
        for pixels in frames:
            offset = (30 * 96 + 40) * 3
            channels.append(max(range(3), key=lambda index: pixels[offset + index]))
        self.assertEqual(channels, [0] * 11 + [1] * 11 + [2] * 11)

    def test_transparent_png_exports_against_black(self) -> None:
        png = self.folder / "transparent.png"
        image = Image.new("RGBA", (12, 8), (255, 0, 0, 0))
        image.paste((0, 255, 0, 128), (6, 0, 12, 8))
        image.save(png)
        target = self.folder / "animation.gif"
        export([png, self.solid[0]], target, Fraction(1, 2), progress=lambda _: None)
        with Image.open(target) as gif:
            self.assertEqual(gif.size, (12, 8))
            self.assertEqual(gif.n_frames, 2)
            first = gif.convert("RGB")
            self.assertEqual(first.getpixel((2, 4)), (0, 0, 0))
            self.assertEqual(first.getpixel((9, 4)), (0, 128, 0))

    def test_identical_gif_images_keep_their_combined_hold(self) -> None:
        target = self.folder / "identical.gif"
        export([self.solid[0]] * 2, target, Fraction(300), progress=lambda _: None)
        with Image.open(target) as gif:
            self.assertEqual(sum(f.info["duration"] for f in ImageSequence.Iterator(gif)), 600_000)

    def test_caps_measured_bytes_without_shortening_either_format(self) -> None:
        rng = random.Random(42)
        for path in self.solid:
            Image.frombytes("RGB", (256, 192), rng.randbytes(256 * 192 * 3)).save(path)
        period = Fraction(2, 5)
        for suffix in (".gif", ".mp4"):
            with self.subTest(format=suffix):
                target = self.folder / f"capped{suffix}"
                full_size = export(self.solid, target, period, progress=lambda _: None)
                cap = full_size // 4
                size = export(self.solid, target, period, cap, progress=lambda _: None)
                self.assertEqual(size, target.stat().st_size)
                self.assertLessEqual(size, cap)
                if suffix == ".gif":
                    with Image.open(target) as gif:
                        self.assertEqual(gif.n_frames, 3)
                        self.assertEqual(sum(f.info["duration"] for f in ImageSequence.Iterator(gif)), 1200)
                else:
                    frames = imageio_ffmpeg.read_frames(str(target))
                    try:
                        self.assertAlmostEqual(next(frames)["duration"], 1.2, places=2)
                    finally:
                        frames.close()

    def test_impossible_cap_reports_error_and_preserves_destinations(self) -> None:
        target = self.folder / "existing.gif"
        target.write_bytes(b"untouched")
        absent = self.folder / "new.gif"
        for destination in (target, absent):
            with self.assertRaisesRegex(ValueError, "1-byte cap"):
                export(self.solid, destination, Fraction(1, 5), 1, progress=lambda _: None)
        self.assertEqual(target.read_bytes(), b"untouched")
        self.assertFalse(absent.exists())
        self.assertFalse(list(self.folder.glob(".gifmaker-*")))

    def test_timing_rejects_empty_sequence_and_invalid_values(self) -> None:
        for count, value in ((0, "1"), (1, "0"), (1, "nan"), (1, "1/0"), (1, "51")):
            with self.subTest(count=count, value=value), self.assertRaises(ValueError):
                frame_period(value, "fps", count, ".gif")


if __name__ == "__main__":
    unittest.main()
