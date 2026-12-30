"""Предупреждения о качестве сборки. Отчёт и кэш остаются на компьютере."""
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
import hashlib
import json
import logging
from pathlib import Path
import sys
import subprocess
import time

from .safety import write_generated

logger = logging.getLogger('build_site')


def _inspect(path):
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        im.load()
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _media(root, records, previous, notes):
    files, originals = {}, defaultdict(list)
    for post in records:
        photos, thumbs = post.get("images") or [], post.get("thumbs") or []
        for i, name in enumerate(photos):
            if i >= len(thumbs) or not thumbs[i] or not (root / thumbs[i]).is_file():
                notes.append('Нет миниатюры: ' + name)
            originals[name].append(str(post.get("id")))
        for key in ['images', 'thumbs', 'views']:
            for src in post.get(key) or []:
                if src:
                    files[src] = root / src
        if post.get('card'):
            files[post['card']] = root / post['card']
    for path in (root / 'images/formats').glob('*.*'):
        files[path.relative_to(root).as_posix()] = path

    def inspect(pair):
        name, path = pair
        try:
            if not path.resolve().is_relative_to((root / 'images').resolve()):
                raise ValueError('вне каталога изображений')
            stat = path.stat()
            stamp = [stat.st_size, stat.st_mtime_ns]
            cached = previous.get(name)
            if cached and cached[:2] == stamp:
                return name, cached
            return name, stamp + [_inspect(path)]
        except Exception as exc:
            notes.append(f'Не удалось проверить {name}: {exc}')
            return name, None

    with ThreadPoolExecutor(max_workers=2) as pool:
        checked = dict(pool.map(inspect, files.items()))
    groups = defaultdict(list)
    for name, ids in originals.items():
        if checked.get(name):
            groups[checked[name][2]].extend(ids)
    for ids in groups.values():
        if len(set(ids)) > 1:
            notes.append("Одинаковые изображения в публикациях " + ', '.join(sorted(set(ids))))
    return checked


def _links(root, previous, notes):
    from check_links import check_all
    from generate_map import check_site, place_site
    from .afisha import load_afisha_catalog
    from .places import museum_directory

    override, coords = museum_directory()
    urls = {place_site(override.get(k, {}), coords.get(k, {}))
            for k in set(override) | set(coords) if not k.startswith('_') and isinstance(coords.get(k, {}), dict)}
    events, errors, _ = load_afisha_catalog(root.parent / "afisha.json")
    notes.extend(errors)
    for item in events:
        urls.update((item.get("url"), item.get("museum_site")))
    urls = sorted(u for u in urls if isinstance(u, str) and u.startswith(('https://', 'http://')))
    now = int(time.time())
    cache = {u: previous[u] for u in urls if u in previous}
    due = sorted((u for u in urls if u not in cache or now-cache[u][0] >= 604800),
                 key=lambda u: cache.get(u, [0])[0])
    if '--offline' not in sys.argv and '--no-update' not in sys.argv:
        # Небольшие очереди в обычной сборке. Полная проверка — по запросу.
        batch = urls if '--check-links' in sys.argv else due[:12]
        if batch:
            for url, result in check_all(batch, lambda u: check_site(u, timeout=4), workers=6).items():
                cache[url] = [now, *result]
    for url, (_, status, reason) in cache.items():
        if status == 'bad':
            notes.append(f'Проверить ссылку: {url} ({reason})')
    logger.info("Ссылки музеев и выставок: %d всего, без результата %d", len(urls), len(urls)-len(cache))
    return cache


def _browser(root, notes):
    bench = root.parent / 'tests' / 'bench_gallery.js'
    if not bench.is_file() or not (root / 'index.html').is_file():
        return {}
    try:
        process = subprocess.run(['node', str(bench), '--audit'], timeout=20,
                                 capture_output=True, encoding='utf8', check=True)
        measured = json.loads(process.stdout)
        return {'Браузер · ' + key + ' (мс)': measured[key]
                for key in ('Старт', 'Сортировка', 'Поиск', 'Сброс', 'Все', 'Опись')}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        notes.append(f'Нет браузерных замеров. Проверьте Node, Playwright и Chromium ({exc})')
        return {}


def audit_site(directory, records, duplicates=(), render_ms=None):
    root = Path(directory)
    cache = root.parent / '.opa-cache' / 'audit.json'
    try:
        prev = json.loads(cache.read_text('utf8'))
    except (OSError, ValueError):
        prev = {}
    report = {}
    notes = [f'Визуально похожие работы, проверить: {a} и {b}' for a, b in duplicates]
    metrics = {}
    for pattern in ('*.html', '*.js', '*.css'):
        for path in root.glob(pattern):
            size = path.stat().st_size
            metrics[path.name] = size
            if size > 1_500_000:
                notes.append(f'Большой файл: {path.name} — {size//1024} КБ')
    if render_ms is not None:
        metrics['index_ms'] = round(render_ms)
    metrics.update(_browser(root, notes))
    for name, value in metrics.items():
        before = prev.get('metrics', {}).get(name)
        timing = name.startswith('Браузер') or name == 'index_ms'
        delta = (80 if name == 'index_ms' or 'Старт' in name else 30) if timing else 50000
        if before is not None and value > before*1.25 and value-before > delta:
            unit = 'мс' if timing else 'байт'
            notes.append(f'Рост {name}: {before} → {value} {unit}')
    report['metrics'] = metrics
    for key, check in [('media', lambda: _media(root, records, prev.get('media', {}), notes)),
                       ('links', lambda: _links(root, prev.get('links', {}), notes))]:
        try:
            report[key] = check()
        except Exception as exc:
            notes.append(f'Диагностика {key}: {exc}')
            report[key] = prev.get(key, {})
    report['warnings'] = sorted(set(notes))
    for warning in report['warnings'][:15]:
        logger.warning('%s', warning)
    logger.info("Проверка сайта: замечаний %d. Отчёт: %s", len(report['warnings']), cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_generated(cache, json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return report


__all__ = ['audit_site']
