"""Автоматические отметки свободного входа. Только искусственные ответы музеев."""
from datetime import date, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitebuild.admission import classify, prepare_admission  # noqa: E402
from sitebuild.afisha import afisha_item  # noqa: E402

TODAY = date(2026, 12, 1)
SHOW = dict(title="Цвет и свет", title_orig="Light & Colour", venue="Музей", city="Москва",
            country="Россия", id="colors", url="https://museum.example/exhibition/colors",
            start="2026-10-10", end="2027-02-28")


def page(text, title="Цвет и свет"):
    return {"title": title, "status": "доступна", "html": "<main>" + text + "</main>"}


class AdmissionTests(unittest.TestCase):
    def test_languages(self):
        for phrase in ('Вход на выставку свободный!', 'Бесплатный вход', 'Вход свободный для всех',
                       'Admission: Free', 'Free admission', 'Entrée libre', 'Eintritt frei', 'Entrada gratuita',
                       'Ingresso libero', '入場無料', '免费入场', 'Стоимость билета: 0 руб.'):
            with self.subTest(phrase=phrase):
                self.assertEqual('free', classify(SHOW, page('<p>'+phrase+'</p>', "Light & Colour – Museum")))

    def test_no_concessions_or_ambiguous_offers(self):
        for text in ('Вход бесплатный для детей', 'Вход свободный по средам',
                     'Вход свободный. Только в день открытия.', 'Вход свободный. Вход по билетам.',
                     'Free admission on Sundays', 'Free entry for members', 'FREE WIFI',
                     '<footer>Вход свободный</footer>', '<p>Вход свободный</p><p>Билет 200 ₽</p>',
                     'Вход свободный по билету в музей', 'Для детей<br>Вход свободный',
                     'Admission £10. Under 16s free', 'Entrée libre le premier dimanche',
                     'Eintritt frei für Kinder', 'Бесплатная экскурсия', 'Вход свободный по регистрации',
                     'Каждую пятницу. Вход свободный', 'Free admission. On Saturdays only.'):
            with self.subTest(text=text):
                self.assertNotEqual('free', classify(SHOW, page(text)))
        free = page('Вход свободный')
        self.assertNotEqual('free', classify(SHOW, dict(free, status='защита сайта')))
        self.assertNotEqual('free', classify(SHOW, dict(free, final='https://museum.example/')))
        self.assertNotEqual('free', classify(SHOW, dict(free, title='Другой проект')))

    def test_schema(self):
        def event(**kw):
            data = {'@type':'ExhibitionEvent', 'name':SHOW['title'], **kw}
            html = '<script type="application/ld+json">'+json.dumps({'@graph':[data]})+'</script>'
            return classify(SHOW, page(html))
        self.assertEqual(event(isAccessibleForFree=True), 'free')
        self.assertEqual(event(offers={'price':"0.00"}), 'free')
        self.assertNotEqual(event(description='Free admission for members only', isAccessibleForFree=True), 'free')
        self.assertNotEqual(event(name="Горы", isAccessibleForFree=True), 'free')
        self.assertNotEqual(event(startDate="2018-03-05", isAccessibleForFree=True), 'free')
        self.assertNotEqual(event(isAccessibleForFree=False, offers={'price':0}), 'free')
        self.assertNotEqual(event(offers=[{'price':0}, {'price':1}]), 'free')
        self.assertNotEqual(event(offers={'price':0,'name':'Children'}), 'free')
        self.assertNotEqual(event(offers={'lowPrice':0,'highPrice':35}), 'free')

    def test_cache_and_offline(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return page("Вход свободный" if len(calls)==1 else "Билеты 500 руб.")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'afisha.json'
            show = dict(SHOW)
            def run(offset, offline=False):
                prepare_admission([show],path,TODAY+timedelta(days=offset),offline=offline,fetch=fetch)
                return 'data-free="1"' in afisha_item(show, [])
            self.assertTrue(run(0))
            self.assertTrue(run(6))
            self.assertTrue(run(6, True))
            self.assertFalse(run(7, True))
            self.assertEqual(len(calls), 1)
            self.assertFalse(run(7))
            self.assertFalse(run(7, True))
            show["url"] += '-changed'
            self.assertFalse(run(8))
            self.assertEqual(len(calls), 3)
            show['free'] = True
            self.assertTrue(run(16))
            show['free'] = False
            self.assertFalse(run(16))
            self.assertEqual(len(calls), 3)

    def test_failed_request_retry_and_archive(self):
        calls=[]
        def fetch(url):
            calls.append(url)
            if len(calls)==1:
                raise TimeoutError
            return page('Free admission')
        with tempfile.TemporaryDirectory() as temp:
            show=dict(SHOW)
            archive=dict(SHOW,end='2024-01-01',url='https://museum.example/closed')
            for offset in (0,0,1):
                prepare_admission([show,archive], Path(temp)/'afisha.json', TODAY+timedelta(days=offset),fetch=fetch)
            self.assertEqual(calls, [SHOW['url']]*2)
            self.assertIn('_free_checked',show)
            self.assertNotIn('_free_checked',archive)


if __name__ == '__main__':
    unittest.main()
