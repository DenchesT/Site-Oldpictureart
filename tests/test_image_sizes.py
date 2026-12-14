"""Размеры в HTML после замены, переименования и удаления изображений."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sitebuild import images


class ImageSizesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "image_sizes.json"
        self.cache.write_text('{"thumb.jpg": [1200, 900], "old.jpg": [20, 10]}', encoding="utf-8")
        settings = patch.multiple(images, OUTPUT_DIR=self.root, SIZES_FILE=self.cache, _image_sizes=None)
        settings.start()
        self.addCleanup(settings.stop)

    @unittest.skipUnless(images.PIL_AVAILABLE, "Для измерения картинок нужен Pillow")
    def test_rebuild_replaces_stale_dimensions(self):
        images.Image.new("RGB", (400, 300)).save(self.root / "thumb.jpg")
        with patch.object(images.Image, "open", wraps=images.Image.open) as reader:
            self.assertEqual(images.size_attrs("thumb.jpg"), ' width="400" height="300"')
            self.assertEqual(images.image_size("thumb.jpg"), (400, 300))
            self.assertEqual(reader.call_count, 1)
        self.assertEqual(images.size_attrs("missing.jpg"), "")
        images.save_image_sizes()
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8")), {"thumb.jpg": [400, 300]})

    @unittest.skipUnless(images.PIL_AVAILABLE, "Для измерения картинок нужен Pillow")
    def test_exif_orientation(self):
        photo = images.Image.new("RGB", (400, 300))
        exif = photo.getexif()
        exif[274] = 6
        photo.save(self.root / "photo.jpg", exif=exif)
        self.assertEqual(images.image_size("photo.jpg"), (300, 400))

    def test_without_pillow_preserves_last_good_cache(self):
        original = self.cache.read_bytes()
        with patch.object(images, "PIL_AVAILABLE", False):
            self.assertEqual(images.image_size("thumb.jpg"), (1200, 900))
            self.assertIsNone(images.image_size("new.jpg"))
            images.save_image_sizes()
        self.assertEqual(self.cache.read_bytes(), original)
        self.assertFalse(self.cache.with_suffix(".json.bak").exists())


if __name__ == "__main__":
    unittest.main()
