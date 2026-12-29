"""Проверки избранного на собранном сайте и устойчивости облачных ключей."""
import json
from pathlib import Path
import unittest

from sitebuild.afisha import _afisha_favorite_key, _afisha_favorites_script

DOCS = Path(__file__).resolve().parent / 'docs'


class MobileFavoritesTests(unittest.TestCase):
    def test_mobile_gallery(self):
        home = (DOCS / 'index.html').read_text(encoding='utf-8')
        css = (DOCS / 'style.css').read_text(encoding='utf-8')
        ui = (DOCS / 'opa-ui.js').read_text(encoding='utf-8')
        self.assertIn('Поиск по названию, художнику или музею', home)
        self.assertNotIn('· клавиша /', home)
        self.assertRegex(home, r'src="opa-ui\.js\?v=[0-9a-f]{10}"')
        self.assertNotIn('mobileControls.appendChild(toolbar)', ui)
        self.assertIn('index-page .card-link:focus-visible::after', css)
        self.assertIn('padding: var(--s4) var(--s2) var(--s5)', css)
        self.assertIn('id="fav-afisha-list"', home)
        self.assertEqual(home.count('class="opa-fav-subhead"'), 2)
        self.assertIn("indexOf('exh_') !== 0", home)

    def test_favorites_scripts_on_both_pages(self):
        for name in ('index.html', 'afisha.html'):
            with self.subTest(page=name):
                html = (DOCS / name).read_text(encoding='utf-8')
                self.assertIn('window.OPA_AFISHA_CATALOG=', html)
                self.assertIn('function getSession()', html)
                self.assertIn('function syncAfishaFavorites()', html)

    def test_cloud_keys_remain_compatible(self):
        key = _afisha_favorite_key('a-mone-moskva')
        # Users already have records keyed by these values in YDB.
        self.assertEqual(key, 'exh_fa520a09911b1f9a798617c448d8d34f')
        self.assertRegex(key, r'^[0-9A-Za-z_-]{1,40}$')

    def test_catalog_escapes_titles_without_losing_text(self):
        item = {'id': 'a-test', 'title': '</script><img onerror=x>',
                'venue': 'Музей', 'city': 'Москва', 'end': '2026-11-30'}
        payload = _afisha_favorites_script([item])
        self.assertEqual(payload.lower().count('</script>'), 1)
        catalog = json.loads(payload.removeprefix('<script>window.OPA_AFISHA_CATALOG=')
                             .removesuffix(';</script>'))
        self.assertEqual(catalog['a-test']['title'], item['title'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
