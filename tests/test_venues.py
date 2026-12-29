"""Проверки независимы от доступности музеев и внешних геокодеров."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import museum_review as review  # noqa: E402
from sitebuild.venues import supplement, retry_due, verify_website  # noqa: E402


class Venues(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "places.json"
        self.event = dict(id='a-1', venue='Музей', city='Калуга', country='Россия')
        self.point = {'a-1': (54.5, 36.2, False)}

    def test_auto_then_offline(self):
        def enrich(key, loc, fields):
            loc['details'] = {'address': 'Ленина, 103', 'site': 'https://museum.example/'}
            return True

        lookup = Mock()
        lookup.enrich.side_effect = enrich
        copy = dict(self.event)
        with patch('museum_review.get_page', return_value=dict(status='доступна', final='https://museum.example/')):
            supplement([self.event], [], self.point, self.path, lookup=lookup)
        self.assertEqual(self.event['address'], 'Ленина, 103')
        self.assertEqual(self.event['museum_site'], 'https://museum.example/')
        supplement([copy], [], {}, self.path, lookup=lookup, offline=True)
        self.assertEqual(self.event, copy)
        lookup.enrich.assert_called_once()

    def test_http_only_museum(self):
        home = 'http://museum.example/'
        point = {'details': {'site': home + 'old'}}
        get = Mock(side_effect=[dict(status='HTTP 404'), dict(status='доступна', final=home)])
        verify_website(point, fresh=True, fetch=get)
        get.assert_called_with(home, timeout=5)
        self.assertEqual(point['details']['site'], home)
        source = dict(museum='Музей', city='Калуга', site=home)
        supplement([self.event], [source], {}, self.path, offline=True)
        self.assertEqual(self.event['museum_site'], home)

    def test_broken_website_falls_back_to_checked_homepage(self):
        point = {'details': {'site': 'https://museum.example/old'}}
        get = Mock(side_effect=[dict(status='HTTP 404'),
                                dict(status='доступна', final='https://museum.example/')])
        verify_website(point, fresh=True, fetch=get)
        self.assertEqual(point['details']['site'], 'https://museum.example/')
        self.assertEqual(get.call_count, 2)
        with patch('sitebuild.venues.retry_due', return_value=False):
            verify_website(point, fresh=True, fetch=lambda u, timeout: dict(status='HTTP 403'))
            self.assertNotIn('site', point['details'])
            self.assertFalse(verify_website(point, fresh=False, fetch=get))
            self.assertEqual(get.call_count, 2)

    def test_editor_wins_and_another_branch_does_not_match(self):
        source = dict(museum='Музей', city='Калуга', site='https://museum.example/', address='Другой дом')
        manual = dict(self.event, address='Свой адрес')
        branch = dict(self.event, venue='Филиал', museum='Музей')
        elsewhere = dict(self.event, city='Новгород')
        supplement([manual, branch, elsewhere], [source], {}, self.path, offline=True)
        self.assertEqual(manual['address'], 'Свой адрес')
        self.assertEqual(manual['museum_site'], source['site'])
        for record in (branch, elsewhere):
            self.assertNotIn('address', record)
            self.assertNotIn('museum_site', record)

    def test_no_guess_for_uncertain_or_virtual(self):
        lookup = Mock()
        sources = [dict(museum='Музей', city='Калуга', virtual=True),
                   dict(museum='Галерея', city='Париж', address_status='unconfirmed')]
        supplement([self.event], sources, self.point, self.path, lookup=lookup)
        supplement([self.event], [], {'a-1': (54.5, 36.2, True)}, self.path, lookup=lookup)
        self.assertNotIn('address', self.event)
        self.assertFalse(lookup.mock_calls)

    def test_sources_and_failures(self):
        lookup = Mock()
        lookup.geocode.return_value = dict(lat=55.0, lon=37.0, precision='exact')
        source = dict(museum='Музей', city='Калуга')
        with patch('sitebuild.venues.retry_due', return_value=True):
            supplement([], [source], {}, self.path, lookup=lookup)
        lookup.enrich.assert_called_once()
        self.assertIn('Музей, Калуга', json.loads(self.path.read_text('utf8')))
        self.assertTrue(retry_due('Музей', self.path.parent))
        self.assertFalse(retry_due('Музей', self.path.parent))


class Review(unittest.TestCase):
    def test_private_redirects_never_opened(self):
        for url in ('file:///file', 'http://127.0.0.1/', 'https://localhost/', 'https://a@b.org'):
            with self.assertRaises(ValueError):
                review.public_url(url)

    def test_cached_batch_and_discovery(self):
        url = 'https://museum.example/'
        fetch = Mock(return_value=dict(url=url, final=url, status='доступна',
                     links=[('Выставки', '/shows'), ('Выставки', '//other.example/')]))
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            for _ in range(2):
                review.download([url, url], cache, fetch=fetch)
            fetch.assert_called_once()
            self.assertEqual(review.related(review.page_for(cache, url), review.PROGRAM, 5), [url + 'shows'])

    def test_date_and_address_are_only_indicators(self):
        self.assertFalse(review.address_match('Калуга, ул. Ленина, 103', 'Ленина 104', 'Калуга'))
        self.assertTrue(review.address_match('Калуга, ул. Ленина, 103', 'ул. Ленина, д. 103', 'Калуга'))
        for when in ('7 февраля 2027', '07.02.2027', 'February 7, 2027', '2027年2月7日'):
            self.assertEqual(review.date_match(when, '2027-02-07')[0], 'дата с годом')
        self.assertFalse(review.date_match('7 февраля 2026', '2027-02-07')[1])


if __name__ == '__main__':
    unittest.main()
