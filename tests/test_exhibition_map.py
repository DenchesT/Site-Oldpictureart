"""Проверка автопривязки без интернета и записи в каталог."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sitebuild.exhibition_map import prepare, resolve, CACHE, REPORT

MAIN = dict(name="Государственная Третьяковская галерея, Москва", city="Москва",
            country="Россия", lat=55.74, lon=37.62, site="https://www.example.org/",
            address="Лаврушинский переулок, 10, Москва")
BRANCH = dict(MAIN, name="Новая Третьяковка", lat=55.73, address="Крымский Вал, 10, Москва")


def event(venue="ГТГ", **fields):
    it = dict(id="a-1", title="Весна", city="Москва", country="Россия", venue=venue,
              start="2026-01-01", end="2099-12-31", url="https://tickets.example/1")
    return dict(it, **fields)


class Matching(unittest.TestCase):
    def test_short_name_spelling_and_aliases(self):
        for venue in ("ГТГ", "Третьяковка", "  ТРЕТЬЯКОВСКАЯ   галерея "):
            self.assertEqual(resolve([event(venue)], [MAIN])[0]["a-1"], MAIN["name"])
        self.assertFalse(resolve([event(city="Тула")], [MAIN])[0])

    def test_website_conflicts_and_address(self):
        it = event("Выставочный зал", url="http://example.org/event")
        self.assertEqual(resolve([it], [MAIN])[0]["a-1"], MAIN["name"])
        self.assertFalse(resolve([it], [MAIN, BRANCH])[0])
        it["address"] = "Крымский вал, д. 10"
        self.assertEqual(resolve([it], [MAIN, BRANCH])[0]["a-1"], BRANCH["name"])

    def test_branch_and_coordinates(self):
        it = event("Новая Третьяковка", museum=MAIN["name"])
        self.assertEqual(resolve([it], [MAIN, BRANCH])[0]["a-1"], BRANCH["name"])
        it = event("Зал", lat=55.73001, lon=37.62)
        self.assertEqual(resolve([it], [MAIN, BRANCH])[0]["a-1"], BRANCH["name"])
        self.assertFalse(resolve([dict(it,approx=True)], [MAIN, BRANCH])[0])

    def test_same_venue_and_new_branch(self):
        it = event("Новый зал",lat=55.5,lon=37.55,address="ул. Новая, 1")
        other = dict(it,id="a-2",lat=55.6,address="ул. Новая, 2")
        links, venues, missing = resolve([it,dict(it,id="a-3"),other],[MAIN])
        self.assertFalse(missing)
        self.assertEqual(len(venues),2)
        self.assertEqual(links["a-1"],links["a-3"])
        self.assertNotEqual(links["a-1"],links["a-2"])

    def test_galleries_share_an_entrance_but_not_other_branches(self):
        first = event("Музей, Зал А", lat=55.74, lon=37.62, address="пер. Второй, д. 5")
        second = event("Музей, Зал Б", id="a-2", address="Переулок Второй, 5")
        third = event("Музей, Зал В", id="a-3", address="Переулок Второй, 7")
        links, _, missing = resolve([second, third, first], [MAIN])
        self.assertEqual(links["a-2"], MAIN["name"])
        self.assertIn("a-3", missing)

    def test_reuse_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = dict(folder=folder, path=folder/"unknown.json", places=folder/"places.json",
                        known=[MAIN["name"]], remember=True)
            with patch("sitebuild.places.museum_info",return_value=MAIN):
                first = event("Экспозиция А",address=MAIN["address"])
                prepare([first,event("Новая площадка",id="a-2",lat=52,lon=36)],**args)
                self.assertTrue((folder/CACHE.name).exists())
                links, venues = prepare([event("Экспозиция А"),event("Новая площадка",id="a-2"),
                                         event("Нет сведений",id="a-3")],**args)
                self.assertEqual(links["a-1"],MAIN["name"])
                self.assertIn(links["a-2"],venues)
                self.assertNotIn("a-3",links)
                report=json.loads((folder/REPORT.name).read_text("utf8"))
                self.assertEqual(len(report["без точной привязки"]),1)
                (folder/CACHE.name).write_text("{","utf8")
                with patch("sitebuild.exhibition_map.atomic_json",side_effect=OSError):
                    self.assertTrue(prepare([event()],**args)[0])


if __name__ == "__main__":
    unittest.main()
