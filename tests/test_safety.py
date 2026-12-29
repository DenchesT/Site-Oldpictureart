"""CI regression tests for automatic Git publication and atomic writes."""
import errno
import importlib.util
import json
import sys
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import preflight  # noqa: E402
spec = importlib.util.spec_from_file_location("safety_under_test", ROOT / "sitebuild/safety.py")
safety = importlib.util.module_from_spec(spec)
spec.loader.exec_module(safety)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        old = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.root / "docs").mkdir()
        (self.root / "docs/index.html").write_text("old")
        (self.root / "build_site.py").write_text("old")
        (self.root / ".gitignore").write_text("ignored.txt\n.env\nnode_modules/\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")

    def git(self, *args):
        return subprocess.run(["git", *args], check=True, capture_output=True).stdout

    def commit_all(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD").strip().decode()

    def test_reads_outgoing_object_without_touching_index(self):
        (self.root / "docs/afisha.html").write_text("committed")
        (self.root / "путь с пробелами.json").write_text("[]")
        tip = self.commit_all()
        (self.root / "docs/afisha.html").write_text("staged")
        self.git("add", "docs/afisha.html")
        (self.root / "docs/afisha.html").write_text("working")
        index = self.git("ls-files", "-s")
        names, data = preflight.snapshot(tip)
        self.assertIn("путь с пробелами.json", names)
        self.assertEqual(data["docs/afisha.html"], b"committed")
        self.assertEqual(self.git("ls-files", "-s"), index)
        self.assertEqual((self.root / "docs/afisha.html").read_text(), "working")

    def test_publication_checks_real_commit_before_push(self):
        self.git("branch", "-M", "main")
        self.git("remote", "add", "origin", "https://github.com/DenchesT/Site-Oldpictureart.git")
        self.git("config", "protocol.https.allow", "never")
        old = self.git("rev-parse", "HEAD").decode().strip()
        self.git("update-ref", "refs/remotes/origin/main", old)
        (self.root / "docs/index.html").write_text("new")
        (self.root / "новый файл.txt").write_text("new")
        (self.root / "build_site.py").unlink()
        (self.root / ".env").write_text("local")
        real_run = subprocess.run
        pushed = []

        def intercept(args, **kw):
            if args[:2] == ["git", "push"]:
                pushed.append(args)
                return subprocess.CompletedProcess(args, 0)
            return real_run(args, **kw)

        with patch.object(preflight, "ROOT", self.root), patch.object(subprocess, "run", intercept), \
                patch.object(preflight, "check", side_effect=[False, True, False, True, True]), \
                patch.object(preflight, "validate", return_value=[]):
            with self.assertRaises(RuntimeError):
                preflight.publish()
            self.assertEqual(self.git("rev-parse", "HEAD").decode().strip(), old)
            with self.assertRaises(RuntimeError):
                preflight.publish()
            self.assertFalse(pushed)
            tip = self.git("rev-parse", "HEAD").decode().strip()
            self.assertNotEqual(tip, old)
            names, _ = preflight.snapshot(tip)
            self.assertNotIn(".env", names)
            self.assertNotIn("build_site.py", names)
            self.assertIn("новый файл.txt", names)
            with patch("builtins.print"):
                preflight.publish()
            self.assertEqual(pushed, [["git", "push", "origin", tip + ":refs/heads/main"]])

    def test_pre_push_validates_snapshot_without_changing_git(self):
        old = self.git("rev-parse", "HEAD").decode().strip()
        (self.root / "docs/index.html").write_text("new")
        tip = self.commit_all()
        (self.root / "docs/index.html").write_text("unstaged")
        status = self.git("status", "--porcelain")
        with patch.object(preflight, "validate", return_value=[]) as validate:
            self.assertTrue(preflight.check(tip, old))
            self.assertEqual(validate.call_args.args[1]["docs/index.html"], b"new")
        self.assertEqual(self.git("status", "--porcelain"), status)
        self.assertEqual(self.git("rev-parse", "HEAD").strip().decode(), tip)

    def test_long_exhibition_notes_in_both_catalogs(self):
        files, data = preflight.working()
        names = ('afisha.json', 'afisha_archive.json')
        catalogs = [json.loads(data[name]) for name in names]
        old_stamp = preflight.catalog_stamp(*catalogs).encode()
        for name, catalog in zip(names, catalogs):
            catalog['exhibitions'][0]['note'] = 'Подробное описание выставки. ' * 100
            data[name] = json.dumps(catalog).encode()
        stamp = preflight.catalog_stamp(*catalogs).encode()
        for page in ('docs/afisha.html', 'docs/passport.html'):
            data[page] = data[page].replace(old_stamp, stamp)
        self.assertEqual(preflight.validate(files, data), [])

    def test_catalog_guards_use_snapshot_data(self):
        files, data = preflight.working()
        self.assertEqual(preflight.validate(files, data), [])
        def changed(filename, edit):
            payload = json.loads(data[filename])
            edit(payload)
            return json.dumps(payload).encode()

        name = 'Музей искусств Толидо, Толидо'
        broken = dict(data)
        broken['artist_info.json'] = changed('artist_info.json', lambda d: d.pop('Эмиль Чех'))
        broken['artist_schools.json'] = changed('artist_schools.json', lambda d: d.pop('Эмиль Чех'))
        broken['museum_overrides.json'] = changed('museum_overrides.json', lambda d: d.pop(name))
        broken['museum_coordinates.json'] = changed('museum_coordinates.json',
            lambda d: d.update({name: dict(precision='approx', lat=41.65, lon=-83.53)}))
        broken['afisha.json'] = changed('afisha.json', lambda d: d['exhibitions'][0].update(note=123))
        errors = preflight.validate(files, broken)
        for msg in ('годы жизни: Эмиль Чех', 'школа для квиза: Эмиль Чех', 'адрес и сайт: ' + name,
                    'метка приблизительная', 'заметка должна быть строкой'):
            self.assertTrue(any(msg in e for e in errors), errors)
        self.assertEqual(preflight.validate(files, data), [])

    def test_deletion_and_multiple_refs(self):
        zero, tip = "0"*40, "a"*40
        self.assertEqual(list(preflight.outgoing([f"a {zero} b {tip}", f"c {tip} d {zero}"])), [(tip, zero)])
        with self.assertRaises(ValueError):
            list(preflight.outgoing([f"ref --help main {zero}"]))

    def test_private_paths_even_if_deleted_in_last_commit(self):
        before = self.git("rev-parse", "HEAD").strip().decode()
        secret = self.root / "private.secret"
        secret.write_text("test")
        self.commit_all()
        secret.unlink()
        tip = self.commit_all()
        self.assertEqual(preflight.private_history(tip, before), ["private.secret"])
        self.assertNotIn("private.secret", preflight.snapshot(tip)[0])

    def test_gitignore_and_private_paths(self):
        for name in (".opa-cache/report.csv", "test.session", ".env.prod", "a.key", "config.secret", "file.log"):
            self.assertFalse(safety.publishable(name))
        (self.root / ".env").write_text("test")
        with patch.object(preflight, 'ROOT', self.root):
            self.assertNotIn('.env', preflight.working()[0])

    def test_fallback_zip_preserves_bytes_and_old_versions(self):
        from zipfile import ZipFile
        files = {"afisha.json": b'{"a": 1}\n', "afisha_archive.json": b'{"b": 2}'}
        target = preflight.export_catalog(files, self.root)
        with ZipFile(target) as archive:
            self.assertEqual(archive.namelist(), list(files))
            self.assertEqual({name: archive.read(name) for name in files}, files)
        self.assertEqual(preflight.export_catalog(files, self.root), target)
        saved = target.read_bytes()
        files["afisha.json"] = b'{"a": 2}'
        self.assertNotEqual(preflight.export_catalog(files, self.root), target)
        self.assertEqual(target.read_bytes(), saved)

    def test_bad_json_and_missing_images(self):
        with patch.object(preflight, 'ROOT', ROOT):
            names, data = preflight.working()
        damaged = dict(data, **{"afisha.json": b'{"a":0,"a":1}'})
        self.assertTrue(any("afisha.json" in e for e in preflight.validate(names, damaged)))
        with self.assertRaises(ValueError):
            preflight.unique([('a', 1), ('a', 1)])
        self.assertTrue(preflight.validate({n for n in names if not n.startswith('docs/images/')}, data))

    def test_stale_catalog_and_duplicate(self):
        with patch.object(preflight, 'ROOT', ROOT):
            files, data = preflight.working()
        current = json.loads(data['afisha.json'])
        archive = json.loads(data['afisha_archive.json'])
        archive['exhibitions'].append(current['exhibitions'][0])
        data['afisha_archive.json'] = json.dumps(archive).encode()
        errors = preflight.validate(files, data)
        self.assertTrue(any('идентификатор' in e for e in errors))
        self.assertTrue(any('docs/afisha.html' in e for e in errors))
        self.assertTrue(any('docs/passport.html' in e for e in errors))


class StorageAndBuildTests(unittest.TestCase):
    def test_atomic_json_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "data.json"
            safety.atomic_json(p, {"title": "Картина"})
            safety.atomic_json(p, {"title": "Музей"})
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"title": "Музей"})
            self.assertEqual(json.loads(p.with_suffix(".json.bak").read_text(encoding="utf-8")), {"title": "Картина"})
            with self.assertRaises(TypeError): safety.atomic_json(p, object())
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"title": "Музей"})

    def test_replace_failure_preserves_data(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "data.json"
            safety.atomic_json(p, [1])
            real = os.replace
            def fail(src, dst):
                if Path(dst) == p: raise OSError("injected")
                return real(src, dst)
            with patch.object(safety.os, "replace", side_effect=fail):
                with self.assertRaises(OSError): safety.atomic_json(p, [2])
            self.assertEqual(json.loads(p.read_text()), [1])

    def test_no_test_commands_in_builder(self):
        source = (ROOT / "build_site.py").read_text(encoding="utf-8")
        for text in ("tests/run.js", "tests/test_safety.py", "npm ci", "playwright install"):
            self.assertNotIn(text, source)

    def test_default_build_publishes_only_after_success(self):
        import build_site
        with patch.object(sys, "argv", ["build_site.py", "--no-update"]), \
                patch.object(build_site, "main") as build, \
                patch.object(preflight, "publish") as publish, \
                patch.object(preflight, "check", return_value=True) as check:
            build.side_effect = OSError("failed render")
            with self.assertRaises(OSError):
                build_site.build_and_publish()
            publish.assert_not_called()
            build.side_effect = None
            build_site.build_and_publish()
            publish.assert_called_once_with()
            sys.argv.append("--no-push")
            build_site.build_and_publish()
            check.assert_called_once_with()
            publish.assert_called_once_with()
        for file in ("rebuild_pages.py", "rebuild.bat"):
            source = (ROOT / file).read_text(encoding="utf-8")
            self.assertNotIn("publish()", source)
            self.assertNotIn("git push", source)

    def test_generated_unchanged_skips_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder, "kuindzhi-berezovaya-roscha-1879.html")
            body = "Берёзовая роща\n"
            safety.write_generated(page, body)
            self.assertEqual(page.read_bytes(), body.encode("utf-8"))
            with patch.object(safety.tempfile, "NamedTemporaryFile") as create:
                safety.write_generated(page, body)
                create.assert_not_called()

    def test_generated_retries_invalid_argument_and_locked_file(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder, "картина.html")
            page.write_bytes(b"old")
            real_replace = os.replace
            attempts = []

            def replace(src, dest):
                self.assertEqual(page.read_bytes(), b"old")
                self.assertEqual(Path(src).read_bytes(), b"new")
                attempts.append(dest)
                if len(attempts) == 1:
                    raise OSError(errno.EINVAL, "Invalid argument")
                if len(attempts) == 2:
                    raise PermissionError(errno.EACCES, "file locked")
                real_replace(src, dest)

            with patch.object(safety.os, "replace", side_effect=replace), \
                    patch.object(safety.time, "sleep") as pause:
                safety.write_generated(page, "new")
            self.assertEqual(pause.call_count, 2)
            self.assertEqual(page.read_bytes(), b"new")
            self.assertEqual(list(page.parent.iterdir()), [page])

    def test_generated_persistent_failure_keeps_original(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder, "картина.html")
            page.write_bytes(b"old")
            for code in (errno.EINVAL, errno.ENOSPC):
                with patch.object(safety.os, "replace", side_effect=OSError(code, "failed")), \
                        patch.object(safety.time, "sleep") as pause:
                    with self.assertRaisesRegex(OSError, "картина.html"):
                        safety.write_generated(page, "new")
                    self.assertEqual(pause.call_count, 5 if code == errno.EINVAL else 0)
                    self.assertEqual(page.read_bytes(), b"old")
                    self.assertEqual(list(page.parent.iterdir()), [page])

    def test_safety_exports(self):
        for name in ("atomic_json", "publishable", "write_generated"):
            self.assertIn(name, safety.__all__)


if __name__ == "__main__":
    unittest.main(verbosity=2)
