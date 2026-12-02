"""Engine tests. Run with: python -m unittest discover tests"""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from polaroid.engine import (
    CropState, FrameSettings, Job, OutputSettings, export_batch, render, render_file,
)
from polaroid.engine.crop import apply_pan, crop_box
from polaroid.engine.geometry import compute_spec


def photo(w, h, color=(40, 120, 200)):
    return Image.new("RGB", (w, h), color)


class GeometryTests(unittest.TestCase):
    def test_dynamic_keeps_photo_aspect_and_longest_edge(self):
        for w, h in [(3000, 2000), (2000, 3000), (1000, 1000)]:
            spec = compute_spec(w, h, FrameSettings(), OutputSettings())
            self.assertAlmostEqual(spec.photo_w / spec.photo_h, w / h, places=6)
            self.assertAlmostEqual(max(spec.frame_w, spec.frame_h), 2048, places=6)
            self.assertGreater(spec.frame_h - spec.photo_h - spec.top, spec.top)  # thick bottom

    def test_strict_frame_target_aspect(self):
        fs = FrameSettings(mode="strict", aspect_preset="portrait_3_4", aspect_target="frame")
        spec = compute_spec(3000, 2000, fs, OutputSettings())
        self.assertAlmostEqual(spec.frame_w / spec.frame_h, 3 / 4, places=6)

    def test_strict_photo_target_aspect(self):
        fs = FrameSettings(mode="strict", aspect_preset="landscape_3_2")
        spec = compute_spec(2000, 3000, fs, OutputSettings())
        self.assertAlmostEqual(spec.photo_w / spec.photo_h, 3 / 2, places=6)

    def test_exact_size_strict(self):
        fs = FrameSettings(mode="strict")
        out = OutputSettings(size_mode="exact", exact_width=1000, exact_height=1300)
        lay = compute_spec(3000, 2000, fs, out).layout()
        self.assertEqual(lay.frame_size, (1000, 1300))

    def test_original_resolution_dynamic(self):
        spec = compute_spec(1234, 567, FrameSettings(), OutputSettings(size_mode="original"))
        self.assertEqual((spec.photo_w, spec.photo_h), (1234, 567))

    def test_pixel_borders(self):
        fs = FrameSettings(border_unit="px", border_top=10, border_side=20, border_bottom=50)
        lay = compute_spec(3000, 2000, fs, OutputSettings()).layout()
        fx, fy, fw, fh = lay.frame
        px, py, pw, ph = lay.photo
        self.assertEqual(px - fx, 20)
        self.assertEqual(py - fy, 10)
        self.assertEqual(fy + fh - (py + ph), 50)


class RenderTests(unittest.TestCase):
    def test_transparent_outside_opaque_inside(self):
        fs = FrameSettings(corner_radius=3)
        res = render(photo(1500, 1000), (1500, 1000), fs, OutputSettings(longest_edge=600))
        img, (fx, fy, fw, fh) = res.image, res.layout.frame
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual(img.getpixel((0, 0))[3], 0)
        no_shadow = render(photo(1500, 1000), (1500, 1000),
                           FrameSettings(corner_radius=3, shadow_opacity=0),
                           OutputSettings(longest_edge=600)).image
        self.assertEqual(no_shadow.getpixel((0, 0))[3], 0)  # rounded corner is clear
        alpha = img.getchannel("A").crop((fx + 20, fy + 20, fx + fw - 20, fy + fh - 20))
        self.assertEqual(alpha.getextrema(), (255, 255))

    def test_no_padding_without_shadow(self):
        fs = FrameSettings(shadow_opacity=0)
        res = render(photo(800, 600), (800, 600), fs, OutputSettings(longest_edge=500))
        self.assertEqual(res.image.size, res.layout.frame_size)

    def test_preview_matches_export_shape(self):
        src = photo(3000, 2000)
        small = src.resize((750, 500))
        fs, out = FrameSettings(mode="strict"), OutputSettings()
        full = render(src, src.size, fs, out)
        prev = render(small, src.size, fs, out, max_size=500)
        self.assertEqual(full.output_size, prev.output_size)
        ratio_full = full.image.width / full.image.height
        ratio_prev = prev.image.width / prev.image.height
        self.assertAlmostEqual(ratio_full, ratio_prev, places=2)


class CropTests(unittest.TestCase):
    def test_center_crop_and_pan_limits(self):
        l, t, r, b = crop_box(3000, 2000, 1.0, None)
        self.assertEqual((l, t, r, b), (500, 0, 2500, 2000))
        crop = apply_pan(CropState(), 3000, 2000, 1.0, 10.0, 0.0)
        self.assertEqual(crop.offset_x, -1.0)
        self.assertEqual(crop_box(3000, 2000, 1.0, crop)[0], 0)


class ExportTests(unittest.TestCase):
    def test_batch_export_unique_names_and_sources_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "a").mkdir()
            (tmp / "b").mkdir()
            sources = [tmp / "a" / "x.jpg", tmp / "b" / "x.jpg"]
            for s in sources:
                photo(400, 300).save(s)
            before = [hashlib.md5(s.read_bytes()).hexdigest() for s in sources]
            out = OutputSettings(output_dir=str(tmp / "out"), longest_edge=300)
            results = export_batch([Job(str(s)) for s in sources], out)
            self.assertTrue(all(r.ok for r in results), results)
            names = sorted(os.listdir(tmp / "out"))
            self.assertEqual(names, ["x_polaroid.png", "x_polaroid_2.png"])
            after = [hashlib.md5(s.read_bytes()).hexdigest() for s in sources]
            self.assertEqual(before, after)

    def test_render_file_respects_exif_orientation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.jpg")
            img = photo(600, 300)
            exif = img.getexif()
            exif[0x0112] = 6  # rotate 90 degrees on display
            img.save(path, exif=exif)
            res = render_file(path, FrameSettings(shadow_opacity=0), OutputSettings())
            self.assertGreater(res.spec.photo_h, res.spec.photo_w)


if __name__ == "__main__":
    unittest.main()
