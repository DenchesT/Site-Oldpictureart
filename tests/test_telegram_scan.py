"""Проверки повторного чтения канала без Telegram, сети и публикации."""
import os
from datetime import datetime
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_site as bs
from sitebuild import refresh, telegram


def photo(number, text="", album=None, day=1):
    return SimpleNamespace(id=number, raw_text=text, grouped_id=album, photo=True,
                           date=datetime(2026, 12, day))


class Channel:
    def __init__(self, messages):
        self.messages = messages

    async def iter_messages(self, channel, min_id):
        for message in reversed(self.messages):
            if message.id > min_id:
                yield message


class VisitPhotos(unittest.IsolatedAsyncioTestCase):
    async def extras(self, messages, processed, full_scan=False):
        channel = Channel([photo(10, "#выставка@oldpictureart"), *messages])
        posts, visits, extras = await telegram.fetch_new_posts(
            channel, processed, full_scan, [{"id": 10}])
        self.assertEqual((posts, visits), ([], []))
        return [[m.id for m in group] for group in extras.get(10, [])]

    async def test_rescan_does_not_repeat_downloads(self):
        messages = [photo(11), photo(12, album=1), photo(13, album=1), photo(14)]
        self.assertEqual(await self.extras(messages, {10, 11, 12, 13, 14}, True), [])
        self.assertEqual(await self.extras(messages, {10, 11, 12}, True), [[13], [14]])
        self.assertEqual(await self.extras(messages, {10, 11}, True), [[12, 13], [14]])

    async def test_late_album_found_on_incremental_scan(self):
        messages = [photo(11), photo(12, album=1), photo(13, album=1)]
        self.assertEqual(await self.extras(messages, {10, 11}), [[12, 13]])
        self.assertEqual(await self.extras(messages, {10, 11, 12, 13}), [])

    async def test_other_text_or_other_day_breaks_sequence(self):
        for full_scan in (True, False):
            self.assertEqual(await self.extras([photo(11, "Новости"), photo(12)],
                                               {10, 11}, full_scan), [])
            self.assertEqual(await self.extras([photo(11, day=2)], {10}, full_scan), [])


class ProxySettings(unittest.TestCase):
    def test_only_local_settings_are_used(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "telegram_proxies.secret"
            self.assertEqual(bs.load_telegram_proxies(path), [])
            path.write_text('[{"server":"example.invalid","port":443,"secret":"dummy"}]')
            self.assertEqual(bs.load_telegram_proxies(path)[0]["port"], 443)
            for raw in ('malformed', 'null', '[{"port": 0, "secret": "dummy"}]'):
                path.write_text(raw)
                with self.assertRaises(ValueError) as error:
                    bs.load_telegram_proxies(path)
                self.assertNotIn("dummy", str(error.exception))


class RebuildSafety(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        self.enterContext(patch.object(bs, "__file__", str(Path.cwd() / "build_site.py")))
        self.enterContext(patch.object(bs, "load_telegram_proxies", return_value=[]))
        self.connect = self.enterContext(patch.object(bs, "connect_with_proxy"))
        self.enterContext(patch.object(bs, "require_credentials", return_value=(0, "", "")))
        self.enterContext(patch.object(bs, "fetch_new_posts", new=AsyncMock(return_value=([], [], {}))))
        self.files = [Path(bs.META_FILE), Path(bs.PROCESSED_FILE), Path(bs.VISITS_FILE)]
        for file in self.files:
            file.write_text("[]")
        self.page = Path(bs.OUTPUT_DIR) / "index.html"
        self.page.parent.mkdir()
        self.page.write_text("previous")

    async def test_missing_ids_stop_import(self):
        self.files[0].write_text('[{"id": 100}]')
        with patch.object(sys, "argv", ["build_site.py"]), self.assertRaisesRegex(
                RuntimeError, "processed_ids"):
            await bs.main()
        self.connect.assert_not_called()

    async def test_conflicting_flags_do_not_reset(self):
        with patch.object(sys, "argv", ["build_site.py", "--rebuild", "--refresh", "10"]), \
                self.assertRaises(ValueError):
            await bs.main()
        self.connect.assert_not_called()
        self.assertEqual(self.page.read_text(), "previous")

    async def test_empty_scan_does_not_reset(self):
        with patch.object(sys, "argv", ["build_site.py", "--rebuild"]), \
                self.assertRaisesRegex(RuntimeError, "--rebuild"):
            await bs.main()
        self.connect.return_value.disconnect.assert_awaited_once()
        self.assertEqual(self.page.read_text(), "previous")

    async def test_reset_retains_json_until_atomic_save(self):
        with patch("builtins.input", return_value="да"):
            refresh.rebuild_reset()
        self.assertFalse(self.page.exists())
        for file in self.files:
            self.assertEqual(file.read_text(), "[]")
            bs.save_json(file, [1])
            self.assertEqual(file.with_suffix(".json.bak").read_text(), "[]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
