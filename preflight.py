"""Быстрая автономная проверка сайта и отправляемых Git-объектов."""
import argparse
from datetime import date
from html.parser import HTMLParser
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from generate_map import map_warnings, place_address, place_site
from generate_quiz import SCHOOL_NAMES, school_of
from site_common import visit_places
from sitebuild.catalog import afisha_id, catalog_stamp, problems
from sitebuild.safety import publishable

ROOT = Path(__file__).resolve().parent
REQUIRED = {'artist_info.json', 'artist_schools.json', 'generate_map.py', 'generate_quiz.py',
            'preflight.py', 'sitebuild/catalog.py', 'sitebuild/venues.py', 'sitebuild/safety.py',
            'museum_review.py', '.githooks/pre-push', 'afisha.json', 'afisha_archive.json', 'docs/afisha.html', 'docs/passport.html',
            'docs/index.html', 'docs/style.css', 'docs/sitemap.xml', 'posts_meta.json',
            'visits_meta.json', 'processed_ids.json', 'museum_overrides.json', 'museum_coordinates.json'}
HEX = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')


def git(*args, data=None):
    return subprocess.run(['git', *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def outgoing(lines):
    """Не используем HEAD. Git может отправлять другую ветку, тег или несколько ссылок."""
    seen = set()
    for line in lines:
        _, tip, _, old = line.split()
        if not HEX.fullmatch(tip) or not HEX.fullmatch(old):
            raise ValueError('Некорректная ссылка Git')
        if tip.strip('0') and (tip, old) not in seen:
            seen.add((tip, old))
            yield tip, old


def private_history(tip, old):
    """Учитываем и файлы, добавленные и удалённые между отправками."""
    revisions = [tip, '--not', '--remotes']
    if old.strip('0') and subprocess.run(['git', 'cat-file', '-e', old],
                                         stderr=subprocess.DEVNULL).returncode == 0:
        revisions = [old + '..' + tip]
    names = git('log', '--name-only', '--diff-filter=AMCRT', '--format=', '-z', '--no-renames',
                *revisions, '--').decode('utf-8').split('\0')
    return sorted({n for n in names if n and not publishable(n)})


def snapshot(tip):
    """Читаем снимок из Git одним пакетом, не запуская его код и не трогая индекс."""
    objects = {}
    for entry in git('ls-tree', '-r', '-z', tip).split(b'\0'):
        if not entry:
            continue
        header, name = entry.split(b'\t', 1)
        mode, _, oid = header.split()
        if mode not in (b'100644', b'100755'):
            raise ValueError('Неожиданный тип файла ' + name.decode())
        objects[name.decode()] = oid
    wanted = {k: v for k, v in objects.items() if k.endswith('.json') or k in
              ('docs/afisha.html', 'docs/passport.html', 'docs/index.html')}
    batch = git('cat-file', '--batch', data=b''.join(v + b'\n' for v in wanted.values()))
    pos, data = 0, {}
    for name, oid in wanted.items():
        end = batch.index(b'\n', pos)
        actual, kind, size = batch[pos:end].split()
        if actual != oid or kind != b'blob':
            raise ValueError('Не удалось получить ' + name)
        pos = end + 1
        data[name] = batch[pos:pos + int(size)]
        pos += int(size) + 1
    return set(objects), data


def working():
    if (ROOT / '.git').exists():
        files = set(git('-C', str(ROOT), 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
                    .decode('utf8').split('\0'))
    else:
        files = {f.relative_to(ROOT).as_posix() for f in ROOT.rglob('*')
                 if f.is_file() and publishable(f.relative_to(ROOT).as_posix())}
    files = {name for name in files if name and (ROOT / name).is_file()}
    return files, {k: (ROOT / k).read_bytes() for k in files if k.endswith('.json') or
                   k in ('docs/afisha.html', 'docs/passport.html', 'docs/index.html')}


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f'повторяется ключ {k!r}')
        result[k] = v
    return result


def valid_url(url):
    try:
        p = urlsplit(url)
        return bool(p.scheme in ('https', 'http') and p.hostname and not p.username and
                    not any(ch.isspace() for ch in url))
    except (ValueError, TypeError, AttributeError):
        return False


class LocalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = set()

    def handle_starttag(self, tag, attrs):
        if tag not in ('a', 'img', 'script', 'link', 'source'):
            return
        for key, value in attrs:
            if key not in ('href', 'src') or not value:
                continue
            url = urlsplit(value)
            if url.scheme or url.netloc or not url.path:
                continue
            target = unquote(url.path).lstrip('/')
            if not target or target.endswith('/'):
                target += 'index.html'
            self.files.add(posixpath.normpath('docs/' + target))


def collection_errors(db):
    """Проверяем содержимое переданного снимка, включая данные из коммита pre-push."""
    errors = []
    posts, visits = db['posts_meta.json'], db['visits_meta.json']
    if isinstance(posts, dict):
        posts = list(posts.values())
    if isinstance(visits, dict):
        visits = list(visits.values())
    if not isinstance(posts, list) or not posts or not isinstance(visits, list):
        return ['Проверьте списки картин и посещений']
    info, schools = db['artist_info.json'], db['artist_schools.json']
    overrides, coords = db['museum_overrides.json'], db['museum_coordinates.json']
    if not all(isinstance(d, dict) for d in (info, schools, overrides, coords)):
        return ['Справочники художников и музеев должны быть объектами JSON']
    artists, quiz, collections = set(), set(), set()
    for post in posts:
        name = (post.get('artist') or '').strip()
        if not name:
            errors.append(f"posts_meta.json — нет автора у {post.get('filename')}")
        else:
            artists.add(name)
            if post.get('images') and ',' not in name:
                quiz.add(name)
        if post.get('museum'):
            collections.add(post['museum'].strip())
    for name in sorted(artists):
        entry = info.get(name) or {}
        born, died = entry.get('born'), entry.get('died')
        if not entry.get('collective') and not (
                type(born) is int and type(died) is int and 0 < born <= died):
            errors.append(f'artist_info.json — проверьте годы жизни: {name}')
        school = (schools.get(name) or {}).get('school') or school_of(name)
        if name in quiz and school not in SCHOOL_NAMES:
            errors.append(f'artist_schools.json — не указана школа для квиза: {name}')

    venues = visit_places(visits, sorted(collections), overrides=overrides)
    museums = {n for n in collections.union(venues.values()) if n and not (overrides.get(n) or {}).get('skip')}
    located = set()
    for name in sorted(museums):
        manual, loc = overrides.get(name) or {}, coords.get(name) or {}
        if not place_address(manual, loc) or not valid_url(place_site(manual, loc)):
            errors.append(f'museum_overrides.json — проверьте адрес и сайт: {name}')
        lat, lon = manual.get('lat', loc.get('lat')), manual.get('lon', loc.get('lon'))
        if not (type(lat) in (float, int) and type(lon) in (float, int)
                and -90 <= lat <= 90 and -180 <= lon <= 180):
            errors.append(f'museum_coordinates.json — проверьте координаты: {name}')
        else:
            located.add(name)
    errors.extend(f'museum_coordinates.json — {name}: {reason}'
                  for name, reason in map_warnings(located, coords, overrides))
    return errors


def validate(names, data):
    errors = ['Отсутствует ' + n for n in sorted(REQUIRED - names)]
    errors.extend('Приватный или временный файл ' + n for n in sorted(names) if not publishable(n))
    db = {}
    for name, raw in data.items():
        if not name.endswith('.json'):
            continue
        try:
            db[name] = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                                  parse_constant=lambda value: int(value))
        except ValueError as exc:
            errors.append(f'{name} — {exc}')
    if errors:
        return errors
    errors.extend(collection_errors(db))
    main, archive = db['afisha.json'], db['afisha_archive.json']
    seen = {}
    for name, obj in [('afisha.json', main), ('afisha_archive.json', archive)]:
        if not isinstance(obj, dict) or not isinstance(obj.get('exhibitions'), list):
            errors.append(f'{name} — отсутствует список exhibitions')
            continue
        if obj.get('updated'):
            date.fromisoformat(obj['updated'])
        for i, item in enumerate(obj['exhibitions'], 1):
            where = f'{name} #{i}'
            issues = problems(item)
            if issues:
                errors.append(where + ' — ' + ', '.join(issues))
                continue
            note = item.get('note', '')
            if not isinstance(note, str) or len(note) > 140:
                errors.append(f"{where} — {item['title']}: заметка должна быть строкой до 140 символов")
            if not valid_url(item['url']):
                errors.append(where + ' — ошибка в URL')
            key = afisha_id(item)
            if key in seen:
                errors.append(f'{where} и {seen[key]} — одинаковый идентификатор {key}')
            seen[key] = where
    if not seen:
        errors.append("Каталог выставок пуст")
    if not isinstance(main.get('sources'), list) or not main['sources']:
        errors.append('afisha.json — нет списка музеев')
    else:
        for i, source in enumerate(main['sources'], 1):
            if not source.get('museum'):
                errors.append(f'sources #{i} — нет названия музея')
            for k in ('url', 'site', 'website', 'address_source'):
                if source.get(k) and not valid_url(source[k]):
                    errors.append(f'sources #{i} — ошибка в {k}')
    stamp = catalog_stamp(main, archive).encode()
    for name in ('docs/afisha.html', 'docs/passport.html'):
        if stamp not in data[name]:
            errors.append(f'{name} не соответствует афише. Выполните python rebuild_pages.py --offline')
    for name in ('docs/index.html', 'docs/afisha.html', 'docs/passport.html'):
        links = LocalLinks()
        links.feed(data[name].decode('utf-8'))
        errors.extend(f'{name} — отсутствует {n}' for n in sorted(links.files - names))
    for key in ('posts_meta.json', 'visits_meta.json'):
        records = db[key]
        for record in records.values() if isinstance(records, dict) else records:
            for filename in [record['filename'], record.get('card'),
                             *record.get('images', []), *record.get('thumbs', [])]:
                if filename and 'docs/' + filename not in names:
                    errors.append(f'{key} — нет docs/{filename}')
    return errors


def export_catalog(data, folder, *, today=None):
    """Снимок именно проверенных байтов. В ZIP ровно два файла в корне."""
    import hashlib
    import tempfile
    from zipfile import ZIP_DEFLATED, ZipFile

    names = ['afisha.json', 'afisha_archive.json']
    day = (today or date.today()).isoformat()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'OldPictureArt_afisha_ready_{day}.zip'
    # Снимки одного дня не затирают друг друга.
    with tempfile.NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
    try:
        with ZipFile(temp, 'w', compression=ZIP_DEFLATED) as archive:
            for name in names:
                archive.writestr(name, data[name])
        with ZipFile(temp) as archive:
            if archive.namelist() != names or archive.testzip() is not None:
                raise ValueError('Не удалось проверить состав или целостность ZIP')
            for name in names:
                if archive.read(name) != data[name]:
                    raise ValueError(f'В архиве изменились данные {name}')
                print(name, 'SHA-256', hashlib.sha256(data[name]).hexdigest())
        if target.exists():
            with ZipFile(target) as old:
                if old.namelist() == names and all(old.read(n) == data[n] for n in names):
                    return target
            target = folder / hashlib.sha256(data[names[0]] + data[names[1]]).hexdigest()[:12] / target.name
            target.parent.mkdir(exist_ok=True)
        temp.replace(target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def check(tip=None, old=None, *, pack=False):
    files, data = snapshot(tip) if tip else working()
    errors = validate(files, data)
    if tip:
        errors.extend('В истории отправки есть приватный или временный файл ' + n
                      for n in private_history(tip, old))
    label = tip[:12] if tip else 'папка проекта'
    if errors:
        print(f'Проверка не пройдена ({label}), ошибок {len(errors)}', file=sys.stderr)
        for error in errors[:15]:
            print('  ' + error, file=sys.stderr)
        return False
    print(f'Проверка пройдена ({label}), файлов {len(files)}')
    if pack:
        target = export_catalog(data, ROOT / '.opa-cache' / 'export')
        print('Архив для чата —', target)
    return True


def publish():
    """После успешной сборки build_site.py. Все изменения проекта идут вместе."""
    if Path.cwd().resolve() != ROOT or git('branch', '--show-current').strip() != b'main':
        raise RuntimeError('Публикация возможна только из корня проекта в ветке main.')
    remote = git('remote', 'get-url', '--push', '--all', 'origin').decode().strip()
    if not re.fullmatch(r'(?:https://|ssh://git@|git@)github\.com[:/]DenchesT/Site-Oldpictureart(?:\.git)?/?',
                        remote, re.I):
        raise RuntimeError('Проверьте адрес origin. Ожидается DenchesT/Site-Oldpictureart.')
    if git('ls-files', '-u') or git('diff', '--cached', '--name-only', '-z'):
        raise RuntimeError('Уже есть подготовленные изменения или конфликт. Завершите их в VS Code.')
    previous = git('rev-parse', 'refs/remotes/origin/main').decode().strip()
    git('merge-base', '--is-ancestor', previous, 'HEAD')
    if not check():
        raise RuntimeError('Исправьте ошибки сборки. Публикация остановлена.')
    paths = (git('diff', '--name-only', '--no-renames', '-z', 'HEAD', '--') +
             git('ls-files', '--others', '--exclude-standard', '-z'))
    if paths:
        if any(not publishable(p.decode()) for p in paths.split(b'\0') if p):
            raise RuntimeError('В изменениях есть приватные или временные файлы.')
        git('--literal-pathspecs', 'add', '-A', '--pathspec-from-file=-', '--pathspec-file-nul', data=paths)
        subprocess.run(['git', 'diff', '--cached', '--check'], check=True)
        tree = git('write-tree').decode().strip()
        errors = validate(*snapshot(tree))
        if errors:
            raise RuntimeError('Проверка подготовленных файлов не пройдена. ' + ' '.join(errors[:5]))
        if tree != git('rev-parse', 'HEAD^{tree}').decode().strip():
            subprocess.run(['git', 'commit', '-m', f'Обновление сайта {date.today().isoformat()}'], check=True)
    tip = git('rev-parse', 'HEAD').decode().strip()
    if tip == previous:
        print('Новых изменений для отправки нет.')
        return
    if not check(tip, previous):
        raise RuntimeError('Коммит остался локально. Отправка остановлена.')
    subprocess.run(['git', 'push', 'origin', f'{tip}:refs/heads/main'], check=True)
    print('Изменения отправлены на GitHub.')


def main():
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--zip', action='store_true', help='создать ZIP из двух проверенных JSON')
    mode.add_argument('--pre-push', action='store_true', help='проверять ссылки из Git на stdin')
    args = parser.parse_args()
    try:
        if args.pre_push:
            return 0 if all(check(tip, old) for tip, old in outgoing(sys.stdin)) else 1
        return 0 if check(pack=args.zip) else 1
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.CalledProcessError) as exc:
        print(f'Ошибка проверки — {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
