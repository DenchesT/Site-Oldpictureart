"""Проверки журналирования и совместимости Telethon без сетевых вызовов."""
import asyncio
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sitebuild import places, telegram, telethon_compat


class LogTests(unittest.TestCase):
    def test_telegram_does_not_log_credentials(self):
        credentials = dict(API_ID="12345678", API_HASH="fake-hash", PHONE="+70000000000")
        with patch.multiple(telegram, TELETHON_AVAILABLE=True, **credentials):
            with self.assertLogs(telegram.logger, level="INFO") as logs:
                self.assertEqual(telegram.require_credentials(), (12345678, "fake-hash", "+70000000000"))
        for secret in credentials.values():
            self.assertNotIn(secret, "\n".join(logs.output))

    def test_skipped_places_do_not_create_museum_pages(self):
        posts = [{"museum": "Музей"}, {"museum": "Частная коллекция"}]
        overrides = {"Частная коллекция": {"skip": True}}
        with patch.object(places, "museum_directory", return_value=(overrides, {})):
            self.assertEqual(places.museum_names(posts, []), ["Музей"])


class WriterTests(unittest.TestCase):
    def test_legacy_writer_gets_wait_closed(self):
        fake_package_names = ['TelethonFakeTLS', 'TelethonFakeTLS.FakeTLS',
                              'TelethonFakeTLS.FakeTLS.TLSInOut']
        saved = {name: sys.modules.get(name) for name in fake_package_names}
        try:
            for name in fake_package_names:
                sys.modules[name] = types.ModuleType(name)
            class FakeTLSStreamWriter:
                def __init__(self, upstream):
                    self.upstream = upstream
            sys.modules[fake_package_names[-1]].FakeTLSStreamWriter = FakeTLSStreamWriter
            self.assertTrue(telethon_compat.patch_faketls_wait_closed())
            self.assertFalse(telethon_compat.patch_faketls_wait_closed())
            class Upstream:
                was_closed = False
                async def wait_closed(self):
                    self.was_closed = True
            up = Upstream()
            asyncio.run(FakeTLSStreamWriter(up).wait_closed())
            self.assertTrue(up.was_closed)
            # Older upstream writer without wait_closed still exits cleanly.
            asyncio.run(FakeTLSStreamWriter(object()).wait_closed())
        finally:
            for name, original in saved.items():
                if original is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = original


if __name__ == '__main__':
    unittest.main(verbosity=2)
