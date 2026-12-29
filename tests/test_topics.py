"""Классификация при сборке, ручные правки и повторная отрисовка без модели."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sitebuild import clip_model, gallery, topics


def scores(**values):
    return {key: values.get(key, 0.0) for key in topics.TOPICS}


class TestTopics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = Path(tmp.name)
        self.image = self.docs / "images" / "test.jpg"
        self.image.parent.mkdir()
        self.image.write_bytes(b"fixture")
        self.post = {"id": 900001, "title": "Без названия", "thumbs": ["images/test.jpg"],
                     "tags": ["картина", "художник"]}

    def test_dictionary(self):
        keys = set(topics.TOPICS)
        for group in (clip_model._PROMPTS, topics._TAGS, topics._RULES):
            self.assertEqual(keys, set(group))

    def test_batch_cache_and_offline_html(self):
        with patch.object(topics, "score_images", return_value=[scores(winter=5, city=2)]) as infer:
            topics.prepare_topics([self.post], self.docs, allow_install=False)
            infer.assert_called_once_with([self.image.resolve()], allow_install=False)
            restored = json.loads(json.dumps(self.post))
            topics.prepare_topics([restored], self.docs)
            self.assertIn('data-topics="city winter"', gallery.card_data(restored)[0])
            restored["title"] = "Зима в Париже"
            topics.prepare_topics([restored], self.docs)
            self.assertIn("paris", topics.topics_for(restored))
            self.assertEqual(infer.call_count, 1)
            self.image.write_bytes(b"replacement")
            infer.return_value = [scores(water=3)]
            topics.prepare_topics([restored], self.docs)
            self.assertEqual(infer.call_count, 2)
            self.assertEqual(topics.topics_for(restored), ["water", "winter", "paris"])

    def test_manual_wins_even_empty(self):
        self.post.update(title="Портрет", tags=["портрет"])
        with patch.object(topics, "_overrides", return_value={"900001": {"winter"}}), \
                patch.object(topics, "score_images") as infer:
            topics.prepare_topics([self.post], self.docs)
            infer.assert_not_called()
            self.assertEqual(topics.topics_for(self.post), ["winter"])
        with patch.object(topics, "_overrides", return_value={"900001": set()}):
            self.assertEqual(topics.topics_for(self.post), [])

    def test_unavailable_model_retries_without_losing_text(self):
        self.post["title"] = "Мост через реку"
        with patch.object(topics, "score_images", side_effect=[RuntimeError("offline"), [scores(night=4)]]) as infer:
            with self.assertLogs("build_site", level="WARNING"):
                topics.prepare_topics([self.post], self.docs)
            self.assertNotIn("auto_topics", self.post)
            self.assertEqual(topics.topics_for(self.post), ["water", "bridges"])
            topics.prepare_topics([self.post], self.docs)
            self.assertEqual(infer.call_count, 2)
            self.assertEqual(topics.topics_for(self.post), ["night", "water", "bridges"])

    def test_missing_and_broken_image_do_not_block_other_paintings(self):
        missing = dict(self.post, id=900002, thumbs=["../test.jpg"])
        other = dict(self.post, id=900003, tags=["портрет"])
        with patch.object(topics, "score_images", return_value=[None, scores(interior=4)]) as infer:
            with self.assertLogs("build_site", level="WARNING"):
                topics.prepare_topics([missing, self.post, other], self.docs)
            self.assertEqual(len(infer.call_args.args[0]), 2)
            self.assertNotIn("auto_topics", missing)
            self.assertNotIn("auto_topics", self.post)
            self.assertEqual(topics.topics_for(other), ["people", "portrait", "interior"])

    def test_paris_requires_location_not_just_a_similar_city(self):
        self.post["title"] = "Мост в Лондоне"
        self.post["description"] = "Автор учился в Париже."
        with patch.object(topics, "score_images", return_value=[scores(paris=8, city=4)]):
            topics.prepare_topics([self.post], self.docs)
        self.assertEqual(topics.topics_for(self.post), ["city", "bridges"])

    @unittest.skipUnless(clip_model._PYTHON.is_file(), "Локальный CLIP не установлен")
    def test_real_model_without_title_or_tags(self):
        posts = json.loads((ROOT / "posts_meta.json").read_text(encoding="utf-8"))
        known = {str(p["id"]): p for p in posts}
        # Имитируем новые записи в памяти. Существующую разметку и JSON не трогаем.
        samples = [dict(self.post, id=900100+i, thumbs=known[pid]["thumbs"])
                   for i, pid in enumerate(("661", "638", "397", "513"))]
        topics.prepare_topics(samples, ROOT / "docs", allow_install=False)
        for post, key in zip(samples, ("bridges", "winter", "still-life", "portrait")):
            self.assertIn(key, topics.topics_for(post), post)


if __name__ == "__main__":
    unittest.main()
