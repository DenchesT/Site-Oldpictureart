# -*- coding: utf-8 -*-
"""Offline regression checks for Old Picture Art personal passport."""
import json
import unittest
from unittest.mock import patch

# The repository runner executes this file by path, not as a package.
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitebuild import passport_ids
from sitebuild.afisha import load_afisha_catalog
from sitebuild.passport import passport_catalog, render_passport_page


class PublishedCatalogTests(unittest.TestCase):
    def test_passport_matches_public_exhibitions(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "docs/passport.html").read_text(encoding="utf-8")
        payload = html.split("window.OPA_PASSPORT_DATA=", 1)[1]
        catalog, _ = json.JSONDecoder().raw_decode(payload)
        events, errors, _ = load_afisha_catalog(root / "afisha.json")
        self.assertEqual(errors, [])
        fields = ("id", "title", "venue", "city", "start", "end")
        self.assertEqual(
            [tuple(it[k] for k in fields) for it in catalog["exhibitions"]],
            [tuple(it[k] for k in fields) for it in events],
        )


class PassportTests(unittest.TestCase):
    def setUp(self):
        registry = patch.multiple(passport_ids, _cache={'artists': {}, 'museums': {}}, _dirty=False)
        registry.start()
        self.addCleanup(registry.stop)
        save = patch('sitebuild.passport.save_passport_registry')
        save.start()
        self.addCleanup(save.stop)
        self.posts = [
            {'id': 101, 'filename': 'work-101.html', 'artist': 'Автор',
             'title': 'Картина', 'museum': 'Музей', 'creation_year': 1892,
             'thumbs': ['images/thumbs/work-101.jpg'], 'images': ['images/work-101.jpg']},
            {'id': 102, 'filename': 'work-102.html', 'artist': 'Автор',
             'title': '</script><script>window.pwned=1</script>',
             'images': ['images/work-102.jpg']},
        ]
        self.visits = []

    def test_catalog_normalizes_ids_and_deduplicates_artists(self):
        with patch('sitebuild.passport.museum_names', return_value=['Музей']):
            data = passport_catalog(self.posts, self.visits)
        self.assertEqual(['101', '102'], [x['id'] for x in data['works']])
        self.assertEqual(['Автор'], [x['name'] for x in data['artists']])
        self.assertEqual(['Музей'], [x['name'] for x in data['museums']])
        self.assertEqual('images/thumbs/work-101.jpg', data['works'][0]['thumb'])

    def test_render_has_privacy_and_safe_catalog(self):
        with patch('sitebuild.passport.museum_names', return_value=['Музей']):
            html = render_passport_page(self.posts, self.visits, exhibitions=[])
        self.assertIn('passport.css', html)
        self.assertIn('passport.js', html)
        self.assertIn('passport-actions.js', html)
        self.assertIn('noindex, nofollow', html)
        self.assertIn('window.OPA_PASSPORT_DATA=', html)
        self.assertNotIn('</script><script>window.pwned', html)
        self.assertIn('Мой арт-паспорт', html)
        self.assertIn('Выставки', html)
        self.assertIn('Коллекции', html)


if __name__ == '__main__':
    unittest.main()
