"""Регрессии карточек. Не нужен Telegram или установленный CLIP."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sitebuild import artwork, similarity


class ArtworkTests(unittest.TestCase):
    def test_title(self):
        for title, expected in [
            ("L'Aqueduc de Marly (Акведук в Марли), 1874", ("Акведук в Марли", "L'Aqueduc de Marly", "1874")),
            ("La baie (Бухта (этюд)), около 1900", ("Бухта (этюд)", "La baie", "около 1900")),
            ("Пейзаж (этюд), 1880-82", ("Пейзаж (этюд)", "", "1880–82")),
        ]:
            self.assertEqual(artwork.names({"title": title}), expected)

    def test_scale_and_units(self):
        for size in ("54,3 × 81,3 см", "543x813 mm", "0.543 х 0.813 м"):
            self.assertEqual(artwork.dimensions(size), (54.3, 81.3))
        for value in (None, "", "0 x 25 см", "30 × 40", "около 20 см"):
            self.assertEqual(artwork.scale_panel({"size": value, "images": ["art.jpg"]}), "")

    def test_responsive_only_for_matching_aspects(self):
        post = {"images": ["image"], "thumbs": ["thumb"], "views": ["view"]}
        sizes = {"image": (900, 600), "thumb": (300, 300), "view": (1800, 1200)}
        with patch.object(artwork, "image_size", side_effect=sizes.get):
            html = artwork.responsive_image(post, 0)
            self.assertIn("image 900w, view 1800w", html)
            self.assertNotIn("thumb", html)

    def test_published_recommendations(self):
        posts = json.loads((ROOT / "posts_meta.json").read_text(encoding="utf-8"))
        by_id = {str(p["id"]): p for p in posts}
        for key in similarity._load().get("related", {}):
            if key not in by_id:
                continue
            hits = similarity.visual_matches(by_id[key], posts)
            ids = [str(h["id"]) for h in hits]
            self.assertNotIn(key, ids)
            self.assertEqual(len(set(ids)), len(ids))
            self.assertLessEqual(len(ids), 6)

    def test_rebuild_on_changed_image_and_preserve_index_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "images").mkdir()
            posts = []
            for key in ("1", "2"):
                filename = f"images/{key}.jpg"
                (root / filename).write_bytes(key.encode())
                posts.append({"id": key, "filename": key + ".html", "images": [filename]})
            with patch.object(similarity, "_INDEX", root / "neighbors.json"), \
                    patch.object(similarity, "nearest_images", return_value=[[1], [0]]) as infer:
                self.addCleanup(similarity._load.cache_clear)
                similarity._load.cache_clear()
                similarity.prepare_similar(posts, root)
                similarity.prepare_similar(posts[::-1], root)
                self.assertEqual(infer.call_count, 1)
                self.assertEqual(similarity.visual_matches(posts[0], posts), [posts[1]])
                (root / "images/1.jpg").write_bytes(b"new")
                infer.side_effect = RuntimeError("offline")
                with self.assertLogs("build_site", level="WARNING"):
                    similarity.prepare_similar(posts, root)
                self.assertEqual(infer.call_count, 2)
                self.assertEqual(similarity.visual_matches(posts[1], posts), [posts[0]])


if __name__ == "__main__":
    unittest.main()
