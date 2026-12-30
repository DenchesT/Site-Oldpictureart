"""Проверки диагностики на искусственных данных, без сети и публикации."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitebuild.audit import audit_site  # noqa: E402
from sitebuild.afisha import afisha_item  # noqa: E402


class BuildAudit(unittest.TestCase):
    def test_bad_image_duplicates_and_growth_are_advisory(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp, patch('sitebuild.audit._links', return_value={}):
            folder = Path(temp) / 'docs'
            (folder / 'images').mkdir(parents=True)
            index = folder / 'index.html'
            index.write_text('ok')
            (folder / 'images/bad.jpg').write_bytes(b'broken')
            for name in ['a', 'b']:
                Image.new('RGB', (12, 12), 'red').save(folder / ('images/' + name + '.jpg'))
            records = [dict(id=i, images=['images/' + name + '.jpg']) for i, name in enumerate(('a','b','bad'))]
            with self.assertLogs('build_site', level='WARNING'):
                audit_site(folder, records, render_ms=50)
                index.write_bytes(b' ' * 1500001)
                report = audit_site(folder, records, [('1', '2')], 350)
            log = '\n'.join(report['warnings'])
            for word in ('bad.jpg', 'миниатюры', 'Одинаковые', 'похожие', 'Большой файл', 'Рост index_ms', 'Рост index.html'):
                self.assertIn(word, log)
            self.assertEqual(len(report['media']), 3)
            self.assertEqual(report, json.loads((folder.parent / '.opa-cache/audit.json').read_text('utf8')))

    def test_free_only_when_confirmed(self):
        event = dict(title='Весна', venue='Музей', city='Москва', country='Россия',
                     id='spring', start='2026-03-01', end='2026-03-15', url='http://example.org')
        self.assertIn('data-free="1"', afisha_item(dict(event, free=True), []))
        self.assertIn('data-free="1"', afisha_item(dict(event, note='Вход свободный.'), []))
        self.assertNotIn('data-free=', afisha_item(dict(event, note='Вход бесплатный для детей.'), []))
        self.assertNotIn('data-free=', afisha_item(dict(event, free=False), []))

    def test_links_without_network(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch('sitebuild.places.museum_directory', return_value=({'M': {'site': 'http://example.org/'}}, {})), \
                patch('sitebuild.afisha.load_afisha_catalog', return_value=([{'url':'https://example.org/show'}], [], '')), \
                patch('check_links.check_all') as check, patch.object(sys, 'argv', ['test']):
            check.side_effect = lambda urls, *a, **k: {url: ('bad', '404') for url in urls}
            folder = Path(temp) / 'docs'
            with self.assertLogs('build_site', level='WARNING'):
                audit_site(folder, [])
                result = audit_site(folder, [])
            self.assertEqual(check.call_count, 1)
            self.assertEqual(len(result['links']), 2)
            self.assertEqual(len(result['warnings']), 2)


if __name__ == '__main__':
    unittest.main()
