"""Недостающие данные площадок. Сохраняем отдельно от редакторской афиши."""
from collections import defaultdict
from datetime import date
import hashlib
import logging
from pathlib import Path
import re

from .text import load_json, save_json

logger = logging.getLogger('build_site')


def retry_due(name, folder='.opa-cache/locations'):
    """Неудачный поиск повторяем в следующую дату. Файл локальный и не попадает в Git."""
    marker = Path(folder) / hashlib.sha256(name.encode()).hexdigest()
    today = date.today().isoformat()
    try:
        if marker.exists() and marker.read_text('ascii') == today:
            return False
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(today, encoding='ascii')
    except OSError:
        pass
    return True


def eligible(record):
    return not (record.get('virtual') or record.get('skip') or
                record.get('address_status') in ('not_applicable', 'unconfirmed'))


def details_for(record, cache):
    name = record.get('venue') or record.get('museum')
    city = record.get('city')
    if not name or not city or not eligible(record):
        return {}
    point = cache.get(f'{name.strip()}, {city.strip()}') or {}
    if point.get('precision') == 'approx':
        return {}
    details = point.get('details') or {}
    for axis in ('lat', 'lon'):
        if axis in record and abs(float(record[axis]) - point.get(axis, 1000)) >= 0.0001:
            return {}
        if axis in details and details[axis] != point.get(axis):
            return {}
    return details


def verify_website(point, *, fresh, fetch=None):
    """Проверяем только новый автоматический URL или вчерашний неудачный ответ."""
    from urllib.parse import urlsplit
    from museum_review import get_page
    details = point.get('details') or {}
    pending = details.get('site_candidate')
    candidate = pending or (details.get('site') if fresh else None)
    if not candidate or (not fresh and not retry_due('website ' + candidate)):
        return False
    fetch = fetch or get_page
    result = fetch(candidate, timeout=5)
    if result['status'] in ('HTTP 404', 'HTTP 410', 'возможная 404'):
        parts = urlsplit(candidate)
        # Берём главную страницу на том же домене, только если она сама доступна.
        if parts.path.strip('/'):
            home = f'https://{parts.netloc}/'
            result = fetch(home, timeout=5)
    if result['status'] == 'доступна' and result['final'].startswith('https://'):
        details['site'] = result['final']
        details.pop('site_candidate', None)
    else:
        details['site_candidate'] = candidate
        details.pop('site', None)
        if fresh:
            retry_due('website ' + candidate)
        logger.info('Сайт из геокодера не подтверждён (%s), проверьте %s', result['status'], candidate)
    return True


def supplement(items, sources, coords, path, *, offline=False, today=None, lookup=None):
    """Совпасть должны и площадка, и город. Название головного музея не заменяет филиал."""
    today = (today or date.today()).isoformat()
    cache = load_json(path, {})
    by_place = defaultdict(list)
    for source in sources:
        if source.get('museum') and source.get('city'):
            by_place[(source['museum'].strip().casefold(), source['city'].strip().casefold())].append(source)

    changed = False
    tried = set()
    for item in sources + items:
        name = (item.get('venue') or item.get('museum') or '').strip()
        city = (item.get('city') or '').strip()
        if not (name and city and eligible(item)):
            continue
        key = f'{name}, {city}'
        matches = by_place[name.casefold(), city.casefold()]
        if any(not eligible(m) for m in matches):
            continue
        is_event = bool(item.get('venue'))
        manual = matches[0] if len(matches) == 1 else {}
        site = item.get('museum_site') or manual.get('site') or manual.get('website')
        address = item.get('address') or manual.get('address')
        point = coords.get(item.get('id'))
        cached = cache.get(key) or {}
        # При наличии редакторского адреса достаточно сайта из каталога.
        # Не ищем повторно сотни точек старых выставок.
        missing = not address or (not site and (not is_event or cached.get('lookup_details')))
        if (missing and not offline and item.get('end', today) >= today and key not in tried
                and not (point and point[2]) and not item.get('approx')):
            tried.add(key)
            helper = lookup
            if helper is None:
                import generate_map as helper
            try:
                if point:
                    if (cached.get('lat'), cached.get('lon')) != point[:2]:
                        cached = dict(lat=point[0], lon=point[1], precision='exact', source='manual')
                elif not cached and not is_event and retry_due('source ' + key):
                    hints = {key: {'address': address}} if address else {}
                    cached = helper.geocode(key, cache, hints, retry_failed=True)
                if cached and cached.get('precision') != 'approx':
                    fields = dict(address=address, site=site, country=item.get('country'))
                    fresh = helper.enrich(key, cached, fields)
                    checked = not site and verify_website(cached, fresh=fresh)
                    if fresh or checked:
                        cache[key] = cached
                        changed = True
                    elif key not in cache:
                        cache[key] = cached
                        changed = True
            except (OSError, ValueError) as exc:
                logger.warning('Афиша, %s — %s', key, type(exc).__name__)
        found = details_for(item, cache)
        if point and (point[2] or (cached and (cached.get('lat'), cached.get('lon')) != point[:2])):
            found = {}
        if not is_event:
            continue
        if not item.get('address') and (address or found.get('address')):
            item['address'] = address or found['address']
            item['auto_address'] = not bool(address)
        website = site or found.get('site') or ''
        if not item.get('museum_site') and re.fullmatch(r'https://[^\s/]+\.[^\s]+', website):
            item['museum_site'] = website
            item['auto_site'] = not bool(site)
    if changed:
        save_json(path, cache)


__all__ = ['retry_due', 'eligible', 'details_for', 'supplement', 'verify_website']
