"""
Генератор карты музеев для Old Picture Art.
Автоматически находит координаты через OpenStreetMap Nominatim API.
Запуск: python generate_map.py
"""

import json
import os
import re
import socket
import ssl
import time
import difflib
import urllib.request
import urllib.parse
import urllib.error
from collections import defaultdict
from html import escape as h
import logging
from pathlib import Path

from sitebuild.safety import write_generated
from site_common import (CLOUD_JS, gallery_brand, head_common, theme_button, scroll_top_button, site_footer,
                         COMMON_JS, SCROLL_TOP_JS, BASE_URL, VISITS_FILE, visit_places, visit_organizers,
                         museum_page, visit_kind_label, MAP_LAYERS_JS, typo_ru, script_json)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

META_FILE = "posts_meta.json"
OUTPUT_DIR = "docs"
CACHE_FILE = "museum_coordinates.json"
OVERRIDES_FILE = "museum_overrides.json"


USER_AGENT = 'OldPictureArt/1.0 (github.com/DenchesT/Site-Oldpictureart)'


def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode())


# ---------------------------------------------------------------- Wikidata

def wikidata_search(query):
    """Ищет координаты через Wikidata.

    Nominatim — это карта, он знает названия объектов так, как они подписаны
    на местности: «Musée d'Orsay», а не «Музей д'Орсе». Поэтому русские
    названия зарубежных музеев он почти не находил — 38 из 50 оставались
    без координат.

    Wikidata — многоязычная база: у неё есть русские метки и синонимы
    («ГМИИ им. А.С. Пушкина», «Метрополитен-музей») и свойство P625 —
    координаты объекта. Поэтому спрашиваем сначала её.
    """
    for qid, entity in wikidata_entities(query):
        claims = entity.get('claims') or {}
        coord = claims.get('P625')          # coordinate location
        if not coord:
            continue
        try:
            value = coord[0]['mainsnak']['datavalue']['value']
            labels = entity.get('labels') or {}
            name = (labels.get('ru') or labels.get('en') or {}).get('value', query)
            return {'lat': float(value['latitude']), 'lon': float(value['longitude']),
                    'display_name': name, 'source': f'wikidata:{qid}', 'precision': 'exact'}
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return None


def wikidata_entities(query):
    """Записи Викиданных по запросу: [(Q-номер, запись)], похожие на музей — первыми.

    Сбой сети здесь не ошибка: возвращается пустой список.
    """
    params = {
        'action': 'wbsearchentities', 'search': query, 'language': 'ru',
        'uselang': 'ru', 'type': 'item', 'limit': 7, 'format': 'json',
    }
    try:
        data = _get_json('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode(params))
    except Exception as e:
        logger.debug(f"    wikidata search «{query}»: {e}")
        return []
    time.sleep(0.4)

    candidates = data.get('search') or []
    if not candidates:
        return []

    # Сначала те, чьё описание похоже на музей — иначе «Прадо» может
    # оказаться футбольным клубом или станцией метро.
    museum_words = ('музе', 'галере', 'коллекц', 'собрани', 'дворец', 'институт',
                    'museum', 'gallery', 'collection', 'palace')
    def looks_like_museum(item):
        text = ((item.get('description') or '') + ' ' + (item.get('label') or '')).lower()
        return any(w in text for w in museum_words)

    ordered = [c for c in candidates if looks_like_museum(c)] + \
              [c for c in candidates if not looks_like_museum(c)]

    ids = [c['id'] for c in ordered[:5]]
    params = {'action': 'wbgetentities', 'ids': '|'.join(ids),
              'props': 'claims|labels', 'languages': 'ru|en', 'format': 'json'}
    try:
        data = _get_json('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode(params))
    except Exception as e:
        logger.debug(f"    wikidata entities: {e}")
        return []
    time.sleep(0.4)

    entities = data.get('entities') or {}
    return [(qid, entities[qid]) for qid in ids if isinstance(entities.get(qid), dict)]


# --------------------------------------------------------------- Nominatim

# Род объекта, как его понимает OpenStreetMap: «tourism=museum»,
# «amenity=fast_food». По адресу музея геокодер с равным правом отдаёт
# и само здание, и кофейню в его вестибюле — так Художественный музей
# Платтсбурга однажды оказался «Tim Hortons, 101 Broad Street».
KIND_SCORE = {
    'tourism': {'museum': 5, 'gallery': 5, 'attraction': 3, 'artwork': 2},
    'amenity': {'arts_centre': 4, 'exhibition_centre': 4, 'library': 3,
                'university': 2, 'college': 2, 'theatre': 2, 'townhall': 2,
                'place_of_worship': 2},
    'historic': {'*': 3},
    'man_made': {'*': 1},
    'building': {'*': 1},
}
# Что музеем не бывает никогда: такие находки сборка отмечает в конце.
NOT_MUSEUM = {'fast_food', 'cafe', 'restaurant', 'bar', 'pub', 'fuel', 'bank',
              'pharmacy', 'parking', 'supermarket', 'convenience', 'hotel',
              'hostel', 'bus_stop', 'bicycle_parking', 'atm', 'toilets',
              'car_wash', 'hairdresser', 'bakery', 'clothes', 'kiosk'}
# Целые роды объектов, которыми музей быть не может. highway — это улица:
# по запросу «Millbank, London» геокодер честно отдаёт улицу, и метка
# встаёт посреди проезжей части, а не на здании музея.
ODD_CLASSES = {'highway', 'shop', 'railway', 'waterway', 'aeroway',
               'boundary', 'landuse', 'natural', 'emergency'}
# Роды, которые значат «нашёлся город или район, а не здание».
CITY_CLASSES = {'boundary', 'place', 'landuse'}


def kind_of(item):
    """Род находки Nominatim одной строкой: «tourism=museum»."""
    cls, typ = (item.get('class') or ''), (item.get('type') or '')
    return f"{cls}={typ}" if cls and typ else ''


def kind_score(kind):
    """Насколько находка похожа на музей: больше — лучше, 0 — не похожа."""
    cls, _, typ = (kind or '').partition('=')
    table = KIND_SCORE.get(cls) or {}
    return table.get(typ, table.get('*', 0))


def odd_kind(kind):
    """Точно не музей: кофейня, заправка, магазин. Пустая строка —
    старая запись в кэше, о роде объекта ничего не известно, не судим."""
    cls, _, typ = (kind or '').partition('=')
    if not cls or kind_score(kind):
        return False
    return cls in ODD_CLASSES or typ in NOT_MUSEUM


def nominatim_search(query, limit=5):
    """Запрос к Nominatim (OpenStreetMap).

    Из нескольких находок берём ту, что больше похожа на музей. Раньше
    брали первую попавшуюся (limit=1), и по адресу музея находилась
    кофейня в том же доме. Порядок Nominatim при этом сохраняется: он
    сортирует по значимости, и при равном роде объекта побеждает первый.
    """
    params = {'q': query, 'format': 'json', 'limit': limit, 'accept-language': 'ru'}
    try:
        data = _get_json('https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(params))
    except Exception as e:
        logger.debug(f"    nominatim «{query}»: {e}")
        time.sleep(2)
        return None
    time.sleep(1.1)  # правила Nominatim: не чаще одного запроса в секунду
    if not data:
        return None
    best = max(range(len(data)), key=lambda i: (kind_score(kind_of(data[i])), -i))
    item = data[best]
    return {
        'lat': float(item['lat']),
        'lon': float(item['lon']),
        'display_name': item.get('display_name', query),
        'source': 'nominatim',
        'precision': 'exact',
        'kind': kind_of(item),
    }


# ------------------------------------------------- адрес, сайт и страна
#
# Координаты музея находятся сами, а адрес, сайт и страну раньше нужно
# было вписывать в справочник руками — и у каждого нового музея страница
# выходила с одной строкой «Где: Оттерло». Теперь, если в справочнике
# чего-то нет, сборка один раз спрашивает сеть и запоминает ответ в кэше
# координат (поле "details"):
#   • Викиданные — официальный сайт (P856) и адрес (P6375), если музей
#     нашёлся там;
#   • OpenStreetMap — что стоит в этой точке: улица, дом, город, страна,
#     сайт. Берём, только если там музей или дом, а не кафе по соседству.
# Справочник по-прежнему главнее: вписанное руками ничем не перебивается.

# В каком порядке пишут дом и улицу. По умолчанию «Houtkampweg 6».
NUMBER_FIRST = {'us', 'gb', 'fr', 'ca', 'au', 'ie', 'nz', 'lu'}   # «39 Boulevard Bonne Nouvelle»
COMMA_NUMBER = {'ru', 'by', 'kz', 'ua'}                           # «улица Волхонка, 12»


def osm_address(addr):
    """«Houtkampweg 6, Оттерло» из разобранного адреса Nominatim.

    Без улицы адреса нет: один город в строке «Адрес» — не адрес.
    """
    addr = addr or {}
    road = next((addr[k] for k in ('road', 'pedestrian', 'square', 'footway') if addr.get(k)), '')
    if not road:
        return ''
    number = (addr.get('house_number') or '').strip()
    code = (addr.get('country_code') or '').lower()
    if not number:
        street = road
    elif code in NUMBER_FIRST:
        street = f"{number} {road}"
    elif code in COMMA_NUMBER:
        street = f"{road}, {number}"
    else:
        street = f"{road} {number}"
    city = next((addr[k] for k in ('city', 'town', 'village', 'municipality', 'hamlet') if addr.get(k)), '')
    return ", ".join(x for x in (street, city) if x)


def clean_site(url):
    """Сайт из чужих данных: только настоящий адрес http(s), иначе пусто."""
    url = (url or '').strip()
    return url if re.match(r'https?://[^\s/]+\.[^\s]+$', url, re.I) else ''


def nominatim_reverse(lat, lon):
    """Что стоит в этой точке: адрес, страна и сайт — или {} при неудаче."""
    params = {'lat': f"{lat:.7f}", 'lon': f"{lon:.7f}", 'format': 'jsonv2', 'zoom': 18,
              'addressdetails': 1, 'extratags': 1, 'accept-language': 'ru'}
    data = _get_json('https://nominatim.openstreetmap.org/reverse?' + urllib.parse.urlencode(params), timeout=8)
    time.sleep(1.1)  # правила Nominatim: не чаще одного запроса в секунду
    if not isinstance(data, dict) or data.get('error'):
        return {}
    addr = data.get('address') or {}
    out = {'country': (addr.get('country') or '').strip()}
    # Адрес и сайт — только если в точке сам музей или просто дом. Кафе,
    # магазин или остановка рядом дали бы чужой адрес и чужой сайт.
    kind = f"{data.get('category') or data.get('class') or ''}={data.get('type') or ''}"
    cls = kind.partition('=')[0]
    if kind_score(kind) >= 3:
        out['address'] = osm_address(addr)
        extra = data.get('extratags') or {}
        out['site'] = clean_site(extra.get('website') or extra.get('contact:website') or extra.get('url'))
    elif cls == 'building' or kind == 'place=house':
        out['address'] = osm_address(addr)
    return {k: v for k, v in out.items() if v}


def _wd_value(claims, prop):
    """Значение свойства Викиданных: предпочтительное, иначе первое обычное."""
    first = None
    for statement in claims.get(prop) or []:
        if statement.get('rank') == 'deprecated':
            continue
        try:
            value = statement['mainsnak']['datavalue']['value']
        except (KeyError, TypeError):
            continue
        if statement.get('rank') == 'preferred':
            return value
        if first is None:
            first = value
    return first


def claims_details(claims):
    """Официальный сайт (P856) и адрес (P6375) из свойств записи Викиданных."""
    out = {}
    site = _wd_value(claims or {}, 'P856')
    if isinstance(site, str):
        out['site'] = clean_site(site)
    address = _wd_value(claims or {}, 'P6375')
    if isinstance(address, dict):
        out['address'] = (address.get('text') or '').strip()
    return {k: v for k, v in out.items() if v}


def wikidata_details(qid):
    """Сайт и адрес музея из Викиданных — по номеру записи."""
    params = {'action': 'wbgetentities', 'ids': qid, 'props': 'claims', 'format': 'json'}
    data = _get_json('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode(params), timeout=8)
    time.sleep(0.4)
    return claims_details(((data.get('entities') or {}).get(qid) or {}).get('claims'))


def wikidata_near(museum_name, lat, lon, within_km=2.0):
    """Сайт и адрес музея из Викиданных — по названию.

    Для музеев, найденных не в Викиданных (по адресу из справочника или в
    OpenStreetMap): у них нет номера записи, а сайт в точке на карте стоит
    не всегда. Запись берётся, только если её координаты — в той же точке,
    что и метка: одноимённый музей в другом городе не подойдёт.
    """
    here = {'lat': lat, 'lon': lon}
    for query in build_queries(museum_name)[:3]:
        for qid, entity in wikidata_entities(query):
            claims = entity.get('claims') or {}
            coord = _wd_value(claims, 'P625')
            try:
                there = {'lat': float(coord['latitude']), 'lon': float(coord['longitude'])}
            except (KeyError, TypeError, ValueError):
                continue
            if distance_km(here, there) > within_km:
                continue
            details = claims_details(claims)
            if details:
                return details
    return {}


def auto_details(loc):
    """Найденные сами адрес, сайт и страна — из записи кэша координат."""
    details = (loc or {}).get('details')
    return details if isinstance(details, dict) else {}


def enrich(museum_name, loc, manual=None, offline=False):
    """Дописывает в запись кэша адрес, сайт и страну, которых нет в справочнике.

    Спрашивает сеть один раз на точку: ответ (пусть и пустой) запоминается
    вместе с координатами, для которых он получен. Метку передвинули —
    спросим заново. Возвращает True, если ходили в сеть.
    """
    manual = manual or {}
    if not loc or loc.get('lat') is None or loc.get('precision') == 'approx':
        return False        # у метки «по городу» адреса быть не может
    want = {k for k in ('address', 'site', 'country') if not (manual.get(k) or '').strip()}
    if 'country' in want:
        parts = [p for p in (loc.get('display_name') or '').split(',') if p.strip()]
        if len(parts) >= 3:             # страна уже есть в полном адресе геокодера
            want.discard('country')
    if not want:
        return False
    known = auto_details(loc)
    if known and abs(known.get('lat', 999) - loc['lat']) < 1e-4 and abs(known.get('lon', 999) - loc['lon']) < 1e-4:
        return False        # для этой точки уже спрашивали
    if offline:
        return False

    found = {}
    source = loc.get('source') or ''
    try:
        if source.startswith('wikidata:'):
            found.update(wikidata_details(source.partition(':')[2]))
        if want - set(found):
            for key, value in nominatim_reverse(loc['lat'], loc['lon']).items():
                found.setdefault(key, value)
        # Сайта (или адреса) в точке не оказалось — спрашиваем Викиданные
        # по названию: так находятся сайты Эрмитажа или Третьяковки,
        # у которых на карте стоит просто «дом».
        if ({'address', 'site'} & want) - set(found) and not source.startswith('wikidata:'):
            for key, value in wikidata_near(museum_name, loc['lat'], loc['lon']).items():
                found.setdefault(key, value)
    except Exception as e:
        # Сеть подвела — ничего не запоминаем, спросим при следующей сборке.
        logger.debug(f"    сведения о «{museum_name}»: {e}")
        return True
    loc['details'] = {'lat': loc['lat'], 'lon': loc['lon'],
                      **{k: found[k] for k in ('address', 'site', 'country') if found.get(k)}}
    got = [found[k] for k in ('address', 'site', 'country') if k in want and found.get(k)]
    if got:
        logger.info(f"  ＋ {museum_name}: " + " · ".join(got))
    # Что не нашлось — говорим один раз и ровно про то, чего нет. Без
    # адреса страница музея остаётся с одним городом — это предупреждение.
    # Сайт необязателен — о нём просто строка в логе.
    missing = [k for k in ('address', 'site') if k in want and not found.get(k)]
    if missing:
        words = {'address': 'адрес', 'site': 'сайт'}
        template = {'address': '"address": "улица дом, город"', 'site': '"site": "https://…"'}
        text = (f"  ? {museum_name}: сам не нашёлся " + " и ".join(words[k] for k in missing)
                + f' — можно вписать в {OVERRIDES_FILE}: "{museum_name}": {{'
                + ", ".join(template[k] for k in missing) + '}')
        if 'address' in missing:
            logger.warning(text)
        else:
            logger.info(text + " (необязательно)")
    return True


def place_address(manual, loc):
    """Адрес места: из справочника, иначе найденный сам."""
    return ((manual or {}).get('address') or '').strip() or auto_details(loc).get('address', '')


def place_site(manual, loc):
    """Сайт места: из справочника, иначе найденный сам."""
    return ((manual or {}).get('site') or '').strip() or auto_details(loc).get('site', '')


# ------------------------------------------------------------ формулировки

def strip_parens(text):
    """«Лувр, Париж (в запаснике)» → «Лувр, Париж»."""
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


def split_parts(museum_name):
    return [p.strip() for p in strip_parens(museum_name).split(',') if p.strip()]


def build_queries(museum_name):
    """Варианты запроса от самого точного к самому общему.

    Раньше спрашивали ровно одной строкой — полным названием с городом.
    Теперь пробуем и отдельные части: у «Отдел личных коллекций,
    ГМИИ им. А.С. Пушкина, Москва» полезная часть в середине.
    """
    parts = split_parts(museum_name)
    if not parts:
        return []

    queries = [strip_parens(museum_name)]
    city = parts[-1] if len(parts) >= 2 else ''

    for part in parts[:-1] if city else parts:
        queries.append(part)
        if city:
            queries.append(f"{part} {city}")

    seen, out = set(), []
    for q in queries:
        q = q.strip(' ,')
        if len(q) > 2 and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    return out


def distance_km(a, b):
    """Расстояние между двумя точками, км."""
    from math import radians, sin, cos, asin, sqrt
    lat1, lon1, lat2, lon2 = map(radians, (a['lat'], a['lon'], b['lat'], b['lon']))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(h))


_city_points = {}


def museum_city(museum_name, manual=None):
    """Город музея: из названия («Музей Фабра, Монпелье»), а если в названии
    его нет — из адреса в справочнике («Кремль, корпус 3, Нижний Новгород»).
    Поле "city" в справочнике главнее того и другого."""
    manual = manual or {}
    if (manual.get('city') or '').strip():
        return manual['city'].strip()
    parts = split_parts(museum_name)
    if len(parts) >= 2:
        return parts[-1]
    addr = [p.strip() for p in (manual.get('address') or '').split(',') if p.strip()]
    if len(addr) >= 2 and not re.search(r'\d', addr[-1]):
        return addr[-1]
    return ''


def city_point(place):
    """Координаты города — опора для проверки находок.

    Города повторяются (в Москве четыре музея, в Париже три), поэтому
    ответ запоминается: лишних запросов к геокодеру не будет.
    """
    if not place:
        return None
    if place not in _city_points:
        _city_points[place] = wikidata_search(place) or nominatim_search(place)
    return _city_points[place]


def wrong_city(museum_name, result, limit_km=100, manual=None):
    """Проверяет, что найденная точка лежит рядом с городом из названия.

    Геокодер охотно отдаёт одноимённое заведение в другой стране:
    «Metropolitan Museum of Art» находился в Бангкоке, «Getty Center» —
    на заправке Nino's Getty в Коннектикуте, а музей истории религии
    из Петербурга — в Гродно. Сверка по расстоянию ловит такое и не
    придирается к написанию: «Нортхемптон» и «Нортгемптон» — один город.

    Город берётся из названия, а если его там нет — из адреса в
    справочнике. Без второго проверять было не с чем, и картинная
    галерея Псковского музея встала в Опочке, а пензенская — в селе
    Белынь: улица Некрасова и улица Советская есть не в одном городе.

    Возвращает расстояние в км, если точка явно не та, иначе None.
    """
    if not result:
        return None
    anchor = city_point(museum_city(museum_name, manual))
    if not anchor:
        return None            # город не опознан — проверять не с чем
    km = distance_km(anchor, result)
    return km if km > limit_km else None


def city_fallback(museum_name, manual=None):
    """Последний рубеж: ставим метку хотя бы на город или страну.

    Для «Частная коллекция, Швейцария» точного адреса не существует
    в принципе, но показать регион на карте всё равно осмысленно —
    такие метки помечаются как приблизительные.
    """
    place = museum_city(museum_name, manual)
    if not place:
        return None
    result = wikidata_search(place) or nominatim_search(place)
    if result:
        result['precision'] = 'approx'
        result['display_name'] = place
    return result


# ------------------------------------------------------------------ geocode

def geocode(museum_name, cache, overrides=None, retry_failed=False, offline=False, stats=None,
            hint=None):
    """Ищет координаты музея: ручной справочник → кэш → Wikidata → Nominatim → город.

    Порядок здесь важнее, чем кажется. Кэш проверяется ДО любых сетевых
    запросов: раньше подсказки {"query": ...} из справочника обрабатывались
    первыми, и 35 музеев переспрашивались в сети при каждом запуске —
    сборка занимала минуты вместо секунд.

    retry_failed=True — заново спросить те названия, что записались в кэш
    как null (иначе одна неудача запоминалась навсегда).
    offline=True — вообще не ходить в сеть, брать только готовое.
    hint — что подсказать в журнале, если место нашлось только по городу
    (афиша зовёт этот же поиск, а поправки у неё в другом файле).
    """
    overrides = overrides or {}
    stats = stats if stats is not None else {}

    def bump(key):
        stats[key] = stats.get(key, 0) + 1

    manual = overrides.get(museum_name) or {}

    # 1. Записи, для которых сеть не нужна никогда
    if manual.get('skip'):
        # «Частная коллекция» — адреса не существует. Раньше Nominatim
        # находил по этому запросу магазин на Волхонке и ставил метку
        # в центре Москвы. Такие записи остаются в списке под картой,
        # но метки не получают.
        logger.info(f"  – (без метки по справочнику) {museum_name}")
        cache.pop(museum_name, None)
        bump('skip')
        return None

    if 'lat' in manual and 'lon' in manual:
        logger.info(f"  ✓ (справочник) {museum_name}")
        result = {'lat': float(manual['lat']), 'lon': float(manual['lon']),
                  'display_name': manual.get('display_name', museum_name),
                  'source': 'override', 'precision': manual.get('precision', 'exact')}
        # Запись переписывается при каждой сборке — найденные раньше адрес
        # и сайт переносим, иначе их пришлось бы спрашивать заново.
        earlier = auto_details(cache.get(museum_name))
        if earlier:
            result['details'] = earlier
        cache[museum_name] = result
        bump('override')
        return result

    # 2. Кэш. Вместе с координатами запоминаем подсказку из справочника,
    #    по которой их искали: поменяли подсказку — ищем заново, иначе
    #    правка справочника молча ни на что не влияла бы.
    #
    #    Подсказка — это содержимое справочника, а НЕ тот запрос, которым
    #    в итоге нашлось. Раньше сравнивали именно с ним, и выходила
    #    ловушка: у «Музея Эжена Будена» в справочнике стоял адрес
    #    «Place Erik Satie, Honfleur», а нашёлся он по названию — значит
    #    записанный запрос никогда не совпадал с ожидаемым, и музей
    #    искался заново каждую сборку. Три таких музея съедали по двадцать
    #    секунд на каждый прогон, хотя координаты давно лежали в кэше.
    wanted_query = (manual.get('address') or manual.get('query') or '').strip()
    wanted_hint = ((manual.get('address') or '').strip() + "\n"
                   + (manual.get('query') or '').strip())
    stale = None      # прежние координаты на случай, если новый поиск не удастся
    if museum_name in cache:
        cached = cache[museum_name]
        if cached:
            # У записей, сделанных до появления поля hint, сверяемся
            # по-старому — один раз: дальше у них появится подсказка.
            known = cached.get('hint')
            changed = (known != wanted_hint) if known is not None else (
                bool(wanted_query) and cached.get('query', '') != wanted_query)
            # Записи, сделанные прежним поиском, брали первую находку
            # Nominatim — так в кэше оказывались кофейни в вестибюле.
            # Такую запись переспрашиваем один раз: теперь из нескольких
            # находок выбирается похожая на музей, а род объекта
            # записывается и служит проверкой на будущее.
            if (not changed and cached.get('source') == 'nominatim'
                    and 'kind' not in cached):
                logger.info(f"  ↻ прежняя запись без рода объекта, "
                            f"проверяю заново: {museum_name}")
                stale = cached
                changed = True
            elif changed:
                logger.info(f"  ↻ подсказка изменилась, ищу заново: {museum_name}")
                stale = cached
            else:
                logger.info(f"  ✓ (из кэша) {museum_name}")
                bump('cache')
                return cached
        elif not retry_failed and not wanted_hint.strip():
            logger.info(f"  – (из кэша, без координат) {museum_name}")
            bump('cache_empty')
            return None
        elif not retry_failed:
            # У названия, которое не нашлось, в справочнике появилась
            # подсказка — значит её вписали как раз затем, чтобы оно
            # нашлось. Прежде такая правка ничего не делала: неудача
            # запомнилась как null, а null проверку подсказки не проходил,
            # и человек добавлял адрес, пересобирал и видел ровно тот же
            # отказ, не понимая, за что.
            logger.info(f"  ↻ появилась подсказка, пробую снова: {museum_name}")

    if offline:
        # Без сети сохраняем прежнюю метку: устаревшие координаты всё равно
        # лучше, чем исчезнувший с карты музей.
        if stale:
            logger.info(f"  ✓ (офлайн, прежние координаты) {museum_name}")
            bump('cache')
            return stale
        logger.info(f"  – (офлайн, пропуск) {museum_name}")
        bump('offline')
        return None

    def remember(result, query):
        # Если музей уже был на карте, а новый поиск увёл его за сотни
        # километров — почти наверняка нашлась не та точка (одинаковые
        # названия улиц и площадей встречаются в разных городах).
        # Координаты всё равно принимаем, но в логе это видно.
        if stale and stale.get('lat') and result.get('lat'):
            from math import radians, sin, cos, asin, sqrt
            lat1, lon1, lat2, lon2 = map(radians, (stale['lat'], stale['lon'],
                                                   result['lat'], result['lon']))
            a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
            km = 6371 * 2 * asin(sqrt(a))
            if km > 50:
                logger.warning(f"  ⚠ {museum_name}: новая точка в {km:.0f} км от прежней "
                               f"(искали «{query}») — проверьте адрес в museum_overrides.json")
        result['query'] = query      # чем нашлось — для разбора в логе
        result['hint'] = wanted_hint  # из чего искали — по нему сверяется кэш
        cache[museum_name] = result
        bump('lookup')
        return result

    # 3. Адрес из справочника: по улице и дому геокодер попадает точнее,
    #    чем по названию музея, поэтому спрашиваем его раньше подсказки.
    #    Только Nominatim: он умеет разбирать строку «улица, дом, город»,
    #    а Викиданные ищут по названиям и на «Place d'Armes, Versailles»
    #    легко вернут площадь с тем же именем в другом городе.
    def accept(result, query):
        """Отбрасывает находку, улетевшую в чужой город: пусть лучше
        сработает следующий способ поиска, чем метка встанет не там."""
        off = wrong_city(museum_name, result, manual=manual)
        if off:
            logger.warning(f"  ✗ {museum_name}: «{query}» нашлось в {off:.0f} км от города "
                           f"({result.get('display_name', '')[:60]}) — не беру")
            return None
        return result

    wanted_address = (manual.get('address') or '').strip()
    if wanted_address:
        found = accept(nominatim_search(wanted_address), wanted_address)
        if found:
            logger.info(f"  ✓ (по адресу) {museum_name} → {found['lat']:.4f}, {found['lon']:.4f}")
            return remember(found, wanted_address)

    # 4. Подсказка из справочника
    if wanted_query:
        found = (accept(wikidata_search(wanted_query), wanted_query)
                 or accept(nominatim_search(wanted_query), wanted_query))
        if found:
            logger.info(f"  ✓ (справочник: «{wanted_query}») {museum_name} → "
                        f"{found['lat']:.4f}, {found['lon']:.4f}")
            return remember(found, wanted_query)

    # 5. Автопоиск по частям названия
    for query in build_queries(museum_name):
        for finder in (wikidata_search, nominatim_search):
            result = accept(finder(query), query)
            if result:
                note = "" if query == museum_name else f" (по запросу «{query}»)"
                logger.info(f"  ✓ {museum_name} → {result['lat']:.4f}, {result['lon']:.4f}"
                            f" [{result['source']}]{note}")
                return remember(result, query)

    # 6. Хотя бы город
    result = city_fallback(museum_name, manual)
    if result:
        logger.warning(f"  ≈ {museum_name} → приблизительно, по месту «{result['display_name']}». "
                       + (hint or f"Метка не на здании — впишите адрес в {OVERRIDES_FILE}: "
                                  f'"{museum_name}": {{"address": "улица дом, город"}}'))
        return remember(result, wanted_query or museum_name)

    # Ничего не нашлось. Если прежние координаты были — оставляем их:
    # потерять метку хуже, чем показать её по старым данным.
    if stale:
        logger.warning(f"  ≈ {museum_name}: заново не нашёлся, оставляю прежние координаты")
        bump('cache')
        return stale

    logger.warning(f"  ✗ Не найдено: {museum_name}")
    cache[museum_name] = None
    bump('not_found')
    return None


def slugify(text):
    t = text.lower()
    t = re.sub(r"[^\w\s-]", "", t, flags=re.UNICODE)
    t = re.sub(r"\s+", "-", t).strip("-")
    return t[:60] or "post"

def been_phrase(n):
    """«Побывал 5 раз», «Побывал 2 раза», «Побывал однажды».

    Было «Побывал — 5 походов». В музей не ходят походом, туда заходят,
    и слово в подписи резало слух. То же правило, что и в подсказке на
    самой карте (beenPhrase), — чтобы они не разошлись.
    """
    if n == 1:
        return "Побывал однажды"
    return f"Побывал {n} {plural_ru(n, 'раз', 'раза', 'раз')}"


def plural_ru(n, one, two, five):
    """Склоняет существительное: 1 картина, 2 картины, 5 картин"""
    n = abs(n) % 100
    if 11 <= n <= 19: return five
    n = n % 10
    if n == 1: return one
    if 2 <= n <= 4: return two
    return five

# Длинные официальные названия стран, которые отдаёт геокодер, в подписи
# не нужны: «Соединённые Штаты Америки» не помещались в строку карточки.
COUNTRY_SHORT = {
    "Соединённые Штаты Америки": "США",
    "Соединённое Королевство": "Великобритания",
    "Российская Федерация": "Россия",
}


def museum_place(museum_name, manual, result):
    """Город и страна для подписи: «Нижний Новгород, Россия».

    Раньше городом считался первый кусок адреса от геокодера, а там стоит
    сам объект, улица или номер дома. Подписи выходили «52, Швейцария»,
    «Tim Hortons, Соединённые Штаты Америки», «瀬戸中央自動車道, Япония»,
    а у Нижегородского музея под названием стояло его же название.
    Теперь город — из названия музея или адреса в справочнике (как
    пишет сам канал), а из ответа геокодера берётся только страна —
    последний кусок полного адреса. Поле "country" в справочнике главнее.
    """
    manual = manual or {}
    city = museum_city(museum_name, manual)
    country = (manual.get('country') or '').strip()
    if not country:
        parts = [p.strip() for p in ((result or {}).get('display_name') or '').split(',') if p.strip()]
        if len(parts) >= 3:          # полный адрес, а не просто название
            country = parts[-1]
    if not country:
        country = auto_details(result).get('country', '')
    country = COUNTRY_SHORT.get(country, country)
    if country == city:
        country = ''
    return city, country


MAP_CONFIG_TEMPLATE = """// Ключи картографических сервисов.
// С ключом Яндекс — подложка по умолчанию на всех картах сайта (карта
// собраний и страницы музеев). Пустая строка — Яндекса просто не будет
// в переключателе, по умолчанию встанет Схема.
//
// ЯНДЕКС.КАРТЫ — нужен ключ от продукта \"Tiles API\" (Подложка карты)
// 1. Кабинет разработчика: https://yandex.ru/maps-api/ → Ключи → Подключить API
// 2. Выберите ИМЕННО \"Tiles API — Подложка карты\".
//    Не JavaScript API: у него другой формат и другие условия.
//    Tiles API бесплатен, лимит 30 запросов в секунду.
// 3. Скопируйте ключ и вставьте между кавычками ниже
// 4. Ограничьте ключ доменом сайта (oldpictureart.ru) — на статическом
//    сайте ключ виден всем в исходниках страницы. Если домен не разрешён,
//    карта сама перейдёт на Схему, а в консоли браузера будет подсказка.
//
// Этот файл сборка не перезаписывает: ключ переживёт пересборку сайта.
window.MAP_KEYS = {
  yandex: ""
};
"""


# =============================== СТИЛИ СТРАНИЦЫ ===============================
# Стили именно этой страницы держим здесь, а не в общем style.css:
# кроме карты музеев они нигде не нужны.
MUSEUMS_CSS = """
.museums-hero { text-align: center; padding: .5rem 1.5rem 0; }
.museums-hero h1 { font-size: 2rem; justify-content: center; display: flex; align-items: center; gap: 10px; }
.museums-stats { color: var(--muted); font-size: .95rem; margin: .3rem 0 0; }
.museums-stats b { color: var(--text); }

/* ---------- панель поиска и сортировки ---------- */
.museums-toolbar {
  max-width: 1500px;
  margin: 1.2rem auto .8rem;
  padding: 0 1.5rem;
  display: flex;
  gap: .6rem;
  align-items: center;
  flex-wrap: wrap;
}
.museums-toolbar .search-box { flex: 1 1 260px; min-width: 0; }
.museum-sort {
  padding: .7rem .9rem;
  font-size: .9rem;
  font-family: inherit;
  border: 1px solid var(--input-border);
  border-radius: 6px;
  background: var(--card-bg);
  color: var(--text);
  cursor: pointer;
}
.museums-toolbar .results-count { flex: 0 0 auto; }

/* ---------- две колонки: карта закреплена, список едет ---------- */
.museums-layout {
  max-width: 1500px;
  margin: 0 auto;
  padding: 0 1.5rem 2rem;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 1.5rem;
  align-items: start;
}

.museums-map-col { position: sticky; top: 1rem; }

.map-shell {
  position: relative;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border);
  box-shadow: 0 4px 20px var(--shadow);
}

/* Подложка окна — цвет моря со схемы. Пустых полос теперь не бывает
   (см. fitWorldHeight), но пока плитки грузятся, окно видно: серое
   выглядело как поломка, морское — как карта, которая вот-вот проявится. */
#map { height: calc(100vh - 8rem); min-height: 420px; z-index: 1; background: #aad3df; }
#map.map-dark { background: #2b3e46; }

.map-expand {
  position: absolute;
  right: 12px;
  bottom: 12px;
  z-index: 500;
  width: 40px;
  height: 40px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--card-bg);
  color: var(--text);
  font-size: 1.1rem;
  cursor: pointer;
  box-shadow: 0 2px 8px var(--shadow);
}
.map-expand:hover { background: var(--border); }

/* развёрнутая карта */
.map-shell.fullscreen {
  position: fixed;
  inset: 0;
  z-index: 3000;
  border-radius: 0;
  border: none;
}
.map-shell.fullscreen #map { height: 100vh; height: 100dvh; }

.map-fallback { padding: 2rem 1rem; text-align: center; color: var(--muted); }

/* ---------- карточки музеев ---------- */
.museums-list-col { display: flex; flex-direction: column; gap: .9rem; min-width: 0; }

.museum-card {
  content-visibility:auto; contain-intrinsic-size:auto 270px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 1rem 1.1rem;
  transition: border-color .2s, box-shadow .2s, transform .2s;
  cursor: pointer;
  scroll-margin-top: 1rem;
}
.museum-card:hover { border-color: var(--active); box-shadow: 0 4px 14px var(--shadow); }
.museum-card.active {
  border-color: var(--active);
  box-shadow: 0 0 0 2px var(--active), 0 6px 18px var(--shadow);
}

.museum-card-head { display: flex; align-items: flex-start; gap: .6rem; justify-content: space-between; }
.museum-card h3 { margin: 0; font-size: 1.08rem; line-height: 1.3; font-weight: 700; }

.museum-badge {
  flex-shrink: 0;
  background: var(--tag-bg);
  color: var(--tag-text);
  border-radius: 20px;
  padding: .15rem .6rem;
  font-size: .8rem;
  font-weight: 700;
  line-height: 1.5;
}
.museum-card.active .museum-badge { background: var(--active); color: #fff; }

.museum-card.active .museum-badge-visit { background: var(--active); color: #fff; }
/* значок с числом походов отличается рамкой: у одного места это число
   картин собрания, у другого — число посещений, и путать их нельзя */
.museum-badge-visit {
  background: none;
  color: var(--active);
  box-shadow: inset 0 0 0 1px var(--active);
}

.museum-location { color: var(--muted); font-size: .85rem; margin: .35rem 0 0; }
.museum-nomap { opacity: .65; font-style: italic; }

/* Побывал: походы в это место */
.museum-visits { margin-top: .7rem; }
.museum-visits h4 {
  margin: 0 0 .3rem;
  font-family: var(--ff-data);
  font-size: .72rem;
  letter-spacing: .1em;
  text-transform: uppercase;
  color: var(--muted);
  font-weight: 400;
}
/* Дата слева, справа название и под ним вид похода. Раньше вид стоял
   третьей колонкой справа — «постоянная экспозиция» туда не влезала. */
.museum-visit-list { list-style: none; margin: 0; padding: 0; display: grid; gap: .45rem; }
.museum-visit-list a {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: baseline;
  column-gap: .5rem;
  font-size: .88rem;
  text-decoration: none;
  color: var(--link);
}
.museum-visit-list a:hover { text-decoration: underline; }
.visit-when {
  font-family: var(--ff-data);
  font-size: .75rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.visit-tag {
  grid-column: 2;
  font-family: var(--ff-data);
  font-size: .68rem;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--muted);
}

/* мозаика миниатюр */
.museum-thumbs { display: flex; gap: 6px; margin-top: .7rem; flex-wrap: wrap; }
.museum-thumb {
  width: 62px;
  height: 62px;
  border-radius: 8px;
  overflow: hidden;
  display: block;
  flex-shrink: 0;
  background: var(--border);
  transition: transform .15s;
}
.museum-thumb:hover { transform: scale(1.06); }
.museum-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
.museum-thumb-more {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--muted);
  font-size: .85rem;
  font-weight: 600;
  border: 1px dashed var(--border);
  background: none;
}

.museum-toggle {
  margin-top: .7rem;
  background: none;
  border: 1px solid var(--border);
  color: var(--link);
  padding: .3rem .8rem;
  border-radius: 15px;
  cursor: pointer;
  font-size: .8rem;
  font-family: inherit;
  transition: background .2s;
}
.museum-toggle:hover { background: var(--border); }

.museum-posts-list { margin: .6rem 0 0; padding-left: 1.2rem; font-size: .85rem; }
.museum-posts-list li { margin-bottom: .2rem; }
.museum-posts-list a { color: var(--link); text-decoration: none; }
.museum-posts-list a:hover { text-decoration: underline; }

/* всплывающее окно на карте */
/* ---------- метки: музейная этикетка ----------
   Метка — не капля, а подпись у картины: карточка на тонкой ножке,
   число работ набрано моноширинным. Цвета берутся из переменных сайта,
   поэтому в тёмной теме метки перекрашиваются вместе со всем остальным. */
.opa-pin, .opa-cluster {
  background: none; border: 0;
  display: flex; flex-direction: column; align-items: center;
}
.pin-card {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 22px; height: 18px; padding: 0 5px;
  background: var(--card-bg); color: var(--active);
  border: 1px solid var(--active); border-radius: 2px;
  font-family: var(--ff-data); font-size: 11px; line-height: 1;
  font-variant-numeric: tabular-nums; white-space: nowrap;
  box-shadow: 0 1px 3px var(--shadow);
}
.pin-stem { width: 1px; height: 9px; background: var(--active); }
.pin-dot { width: 5px; height: 5px; border-radius: 50%; background: var(--active); }

/* приблизительные координаты — пунктиром, чтобы не выдавать их за точные */
.opa-pin.approx .pin-card { border-style: dashed; opacity: .75; }

/* место, где работ собрания нет, а поход был: этикетка залита,
   чтобы её число не путали с числом картин */
.opa-pin.visit-only .pin-card { background: var(--active); color: var(--card-bg); }
.opa-pin.visit-only:hover .pin-card,
.opa-pin.visit-only.active .pin-card { background: var(--card-bg); color: var(--active); }

.opa-pin:hover .pin-card,
.opa-pin:focus-visible .pin-card,
.opa-pin.active .pin-card {
  background: var(--active); color: var(--card-bg); border-color: var(--active);
}
.opa-pin.active .pin-card { box-shadow: 0 0 0 2px var(--card-bg), 0 0 0 3px var(--active); }
.opa-pin:focus-visible, .opa-cluster:focus-visible { outline: none; }

/* стопка карточек: за передней видно, что музеев несколько */
.cl-stack { position: relative; width: 34px; height: 24px; }
.cl {
  position: absolute; left: 0; top: 0; width: 28px; height: 19px;
  background: var(--card-bg); border: 1px solid var(--active); border-radius: 2px;
}
.cl-2 { transform: translate(5px, 5px); opacity: .4; }
.cl-1 { transform: translate(2.5px, 2.5px); opacity: .7; }
.cl-0 {
  display: flex; align-items: center; justify-content: center;
  border-width: 1.4px; color: var(--active);
  font-family: var(--ff-data); font-size: 12px; line-height: 1;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 1px 3px var(--shadow);
}
.opa-cluster:hover .cl-0, .opa-cluster:focus-visible .cl-0 {
  background: var(--active); color: var(--card-bg);
}
/* усики, которыми расходятся совпавшие метки */
.leaflet-cluster-spider-leg { stroke: var(--active); stroke-opacity: .55; }

.leaflet-popup-content { margin: .8rem 1rem; font-family: inherit; }
/* название — отдельной строкой и не под крестиком закрытия */
.leaflet-popup-content b { display: block; font-size: .95rem; line-height: 1.25; margin: 0 14px 2px 0; }
.popup-link { color: var(--active); }
.popup-page { display: block; margin: .35rem 0 .1rem; font-weight: 600; }
.museum-page-more { margin: var(--s2) 0 0; font-size: var(--fs-sm); }
.museum-page-more + .museum-site { margin-top: var(--s1); }
.museum-page-link { color: var(--link); text-decoration: none; border-bottom: 1px solid transparent; }
.museum-page-link:hover, .museum-page-link:focus-visible { border-bottom-color: currentColor; }
.popup-place { color: #555; font-size: .85rem; }

/* Тёмная карта. Инверсия с поворотом оттенка — вода остаётся синеватой,
   а не становится оранжевой, как при простом invert. */
#map.map-dark .leaflet-tile-pane {
  filter: invert(1) hue-rotate(180deg) brightness(.92) contrast(.9) saturate(.85);
}
/* Метки и подписи инвертировать не нужно — они наши, а не с тайлов */
#map.map-dark .leaflet-marker-pane,
#map.map-dark .leaflet-popup-pane,
#map.map-dark .leaflet-control-container { filter: none; }

/* маркер приблизительного расположения */
.marker-approx { opacity: .55; }

/* ---------- телефон и планшет ---------- */
@media (max-width: 1000px) {
  .leaflet-popup-content { margin: .55rem .8rem; font-size: 12.5px; line-height: 1.35; }
  .leaflet-popup-content b { font-size: 13.5px; }
  .popup-place { font-size: 12px; }
  .museums-layout { grid-template-columns: 1fr; gap: 1rem; padding: 0 .8rem 2rem; }
  .museums-map-col { position: static; }
  #map { height: 320px; min-height: 0; }
  .museums-toolbar { padding: 0 .8rem; }
  .museums-hero h1 { font-size: 1.5rem; }
}

@media (max-width: 480px) {
  .museums-hero { padding: .3rem .8rem 0; }
  .museums-hero h1 { font-size: 1.25rem; }
  .museums-stats { font-size: .85rem; }
  .museum-card { padding: .8rem .9rem; }
  .museum-card h3 { font-size: 1rem; }
  .museum-thumb { width: 54px; height: 54px; }
  .museum-sort { flex: 1 1 100%; }
}
/* Фильтры и действия карты */
.museums-toolbar, .map-area, .museum-tools, .map-events, #museum-sheet { font-family: var(--sans); }
.map-filters, .museum-tools, .map-area { display:flex; flex-wrap:wrap; align-items:center; gap: .5rem; }
#museum-search, #museum-sort, #map-near { height:46px; font-size:1rem; }
.map-personal { display:block; font-family:var(--sans); color:var(--gold); margin-top:.4rem; }
.map-filters { width:100%; padding-block:.2rem; }
.map-chip, .museum-tools > :is(a,button), .sheet-list {
  display:inline-flex; align-items:center; justify-content:center; gap:.45rem;
  padding:.48rem .9rem; min-height:38px; border-radius:2rem;
  font: .93rem/1.2 var(--sans); color:var(--text); background:var(--panel);
  border:1px solid transparent; text-decoration:none; cursor:pointer;
}
.map-chip:hover, .museum-tools > :is(a,button):hover, .sheet-list:hover { border-color:var(--active); }
.map-chip[aria-pressed=true], .museum-tools button[aria-pressed=true], #map-here {
  background:var(--active); color:var(--on-active);
}
.museums-page [hidden] { display:none !important; }
.map-passport { margin-left:auto; color:var(--link); }
#map-near { min-height:44px; border-color:var(--input-border); background-color:var(--card-bg); }
#map-near[aria-pressed=true] { background:var(--active); }
#map-reset { color:var(--reset-text); background:var(--reset-bg); }
#map-notice:empty, #museum-found:empty { display:none; }
#tour { padding:1rem; border:1px solid var(--border); margin-bottom:1rem; }
#tour button { padding:.45rem; color:var(--active); font:inherit; border:0; background:none; cursor:pointer; }
#tour li { overflow-wrap:anywhere; margin:.35rem 0; }
#tour ol { padding-left:1.5rem; }
#map-notice, #museum-found, #area-count { color:var(--muted); font-size:.92rem; }
#museum-found { margin-left:auto; }
.map-area { padding:.55rem .7rem; background:var(--card-bg); border-bottom:1px solid var(--border); }
.map-area #area-count { margin-left:auto; }
.map-shell.fullscreen { display:flex; flex-direction:column; }
.map-shell.fullscreen #map { flex:1; min-height:0; }
.museums-map-col:has(.fullscreen) { z-index:3100; }
.map-expand { bottom:26px; }
#map { height:calc(100vh - 10rem); }
.show-dot, .has-shows::after {
  background:var(--gold); width:10px; height:10px; border-radius:50%;
  box-shadow:0 0 0 2px var(--card-bg);
}
.has-shows::after { content:""; position:absolute; top:-3px; right:5px; }
.map-chip[aria-pressed=true] .show-dot { background:var(--on-active); box-shadow:none; }
.museum-tools { margin-top:.7rem; }
.museum-tools > :is(a,button) { min-height:36px; font-size:.87rem; padding:.45rem .75rem; }
.museum-tools > a { background:transparent; color:var(--link); border-color:var(--border); }
.map-distance { color:var(--gold); font-weight:bold; margin-left:.5rem; white-space:nowrap; }
.map-events { border-block:1px solid var(--rule-soft); padding:.55rem 0; margin-top:.8rem; font-size:.94rem; }
.map-events summary { cursor:pointer; font-weight:bold; color:var(--gold); }
.map-events a { display:block; margin-top:.6rem; color:var(--link); text-decoration:none; line-height:1.35; }
.map-events a:hover { text-decoration:underline; }
.map-events small { display:block; color:var(--muted); font-size:.85rem; }
.opa-popup .museum-tools { gap:.3rem; }
.opa-popup .museum-tools > :is(a,button) { font-size:13px; padding:.35rem .65rem; }
.opa-popup .map-events { max-height:130px; overflow:auto; }
#museum-sheet {
  position:fixed; inset:auto 0 0; margin:0 auto; width:100%; max-width:620px;
  background:var(--card-bg); color:var(--text); padding:0; border:0;
  max-height:72vh; max-height:72dvh; border-radius:18px 18px 0 0;
  overscroll-behavior:contain; box-shadow:0 -4px 30px #0002;
}
#museum-sheet::backdrop { background:#151c293d; }
body:has(#museum-sheet[open]) { overflow:hidden; }
.sheet-bar { height:45px; touch-action:none; cursor:grab; position:sticky; top:0; background:var(--card-bg); }
.sheet-bar span { width:44px; height:5px; background:var(--border); position:absolute; top:13px; left:calc(50% - 22px); border-radius:6px; }
.sheet-bar button { position:absolute; right:6px; top:0; width:44px; height:44px; background:none; color:var(--text); border:none; font-size:26px; cursor:pointer; }
.sheet-body { padding:0 1.15rem calc(1.25rem + env(safe-area-inset-bottom)); overflow-wrap:anywhere; }
.sheet-body h2 { font: bold 1.38rem/1.18 var(--display); margin:0; }
.sheet-body .museum-address { margin-top:.35rem; }
.sheet-body .museum-thumbs { margin:.85rem 0 0; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.45rem; }
.sheet-body .museum-thumb { width:100%; height:auto; aspect-ratio:1.35; }
.sheet-body .museum-thumb img { width:100%; height:100%; object-fit:cover; }
.sheet-body .museum-tools > *, .sheet-list { min-height:42px; }
.sheet-links { display:flex; align-items:center; gap:1rem; margin-top:1rem; flex-wrap:wrap; }
@media (max-width:1000px) {
  #map { height:320px; height:round(down, clamp(300px,44vh,460px), 2px); }
  .map-passport { margin-left:0; }
  .map-filters { gap:.4rem; }
  .map-chip { font-size:.88rem; padding:.45rem .75rem; min-height:40px; }
  .map-area { padding:.45rem; gap:.3rem; }
  .map-area .map-chip { padding-inline:.65rem; }
  .museums-toolbar .search-box { flex-basis:100%; }
  .museums-toolbar .museum-sort { flex:1 1 155px; min-width:0; max-width:100%; }
  .museum-tools > :is(a,button) { min-height:42px; }
}
@media (max-width:480px) {
  .museums-toolbar .museum-sort { flex-basis:100%; }
  .museums-toolbar #map-near { flex:auto; }
}
@media (prefers-reduced-motion:no-preference) {
  #museum-sheet[open] { animation:sheet-up .18s ease-out; }
  @keyframes sheet-up { from { transform:translateY(100%); } }
}

"""

# ============================= СКРИПТ СТРАНИЦЫ ================================
MUSEUMS_JS = """
// ------------------------------------------------ слои карты
// Подложки, переключатель, запоминание выбора и тёмная тема — общие со
// страницами музеев: OPA_MAP в site_common.py (MAP_LAYERS_JS). По
// умолчанию — Яндекс, если в map-config.js есть ключ.
//
// Тёмной подложки в списке нет намеренно: бесплатные тёмные тайлы имеют
// привычку внезапно требовать ключ — так и случилось с CARTO, чьи схемы
// стояли здесь раньше и в один день начали отдавать «API key required».
// Поэтому тёмный режим делается CSS-фильтром поверх любой схематичной
// карты: зависимостей нет, отвалиться нечему.
var map = null, markers = {}, layers = {}, layerControl = null, clusterGroup = null;
var updateMapTheme = function () {};

// Самый мелкий масштаб, при котором мир не ниже окна карты.
//
// На уровне z мир в проекции Меркатора — квадрат 256·2^z точек. Если окно
// выше этого квадрата, над Арктикой и под Антарктидой видна подложка.
// Поэтому уровень берётся с округлением вверх: мир чуть выше окна лучше,
// чем окно чуть выше мира. Пересчитывается при каждом изменении размера:
// у развёрнутой на весь экран карты и у карты на телефоне он разный.
function fitWorldHeight() {
  if (!map) return;
  var h = map.getSize().y;
  if (!h) return;
  var z = Math.max(1, Math.ceil(Math.log(h / 256) / Math.LN2));
  map.setMinZoom(z);
  if (map.getZoom() < z) map.setZoom(z);
}

function initMap() {
  if (typeof L === 'undefined') {
    var box = document.getElementById('map');
    if (box) box.innerHTML = '<p class="map-fallback">Карта не загрузилась — проверьте соединение.<br>Список музеев доступен рядом.</p>';
    return;
  }

  // Серые поля сверху и снизу — это подложка самого окна карты, видная
  // там, где мир кончился. В проекции Меркатора он ограничен широтой
  // ±85°, и на мелком масштабе окно оказывалось выше целого мира.
  //
  // Три меры сразу:
  //   • maxBounds с вязкостью 1 — мир нельзя стащить вверх или вниз
  //     за край: карта упирается, как бумага в рамку;
  //   • minZoom считается от высоты окна (fitWorldHeight ниже) — мир
  //     всегда не ниже окна, и пустых полос не остаётся вовсе;
  //   • worldCopyJump — при прокрутке через Тихий океан метки
  //     перепрыгивают на соседнюю копию мира, а не остаются позади.
  // По долготе запас в две копии мира: вбок крутить можно свободно.
  map = L.map('map', {
    scrollWheelZoom: true,
    worldCopyJump: true,
    maxBounds: [[-85.0511, -540], [85.0511, 540]],
    maxBoundsViscosity: 1.0
  }).setView([48, 10], 4);
  fitWorldHeight();
  map.on('resize', fitWorldHeight);
  map.on('resize', explore.resizePopup);

  // Подложка — ДО меток: любая ошибка в метках не должна оставить вместо
  // карты серое поле. Карта темнеет и светлеет вместе с сайтом.
  try {
    var base = OPA_MAP.attach(map, document.getElementById('map'));
    layers = base.layers;
    layerControl = base.control;
    updateMapTheme = base.update;
  } catch (e) {
    console.error('Подложки не подключились:', e);
  }

  // Подложка обязана быть хоть какая-то: пустая карта выглядит как поломка,
  // а Leaflet.markercluster вдобавок падает с «Map has no maxZoom specified»,
  // если ни один слой не задал максимальное приближение.
  if (!hasBaseLayer()) {
    if (layers['Схема']) layers['Схема'].addTo(map);
    else L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(map);
  }

  // Метки — в последнюю очередь и под присмотром: карта со списком музеев
  // полезнее, чем пустой экран из-за одной сломавшейся библиотеки.
  try {
    addMarkers();
  } catch (e) {
    console.error('Метки на карту не встали:', e);
  }
  updateMapTheme();
}

function hasBaseLayer() {
  var found = false;
  map.eachLayer(function (l) { if (l instanceof L.TileLayer) found = true; });
  return found;
}

// Метка-этикетка: карточка с числом работ, ножка и точка ровно на месте музея.
function pinIcon(m) {
  // Где работ собрания нет, а поход был, — на этикетке число походов
  // и точка вместо цифры не годится: пустая метка ничего не говорит.
  var onlyVisit = !m.count && m.visits;
  return L.divIcon({
    className: 'opa-pin' + (m.onShow ? ' has-shows' : '') + (m.approx ? ' approx' : '') + (onlyVisit ? ' visit-only' : ''),
    html: '<span class="pin-card">' + (m.count || m.visits || m.currentCount || (MAP_EVENTS[m.id] || []).length || '•') + '</span>' +
          '<span class="pin-stem"></span><span class="pin-dot"></span>',
    iconSize: [46, 32],
    iconAnchor: [23, 32],
    popupAnchor: [0, -30]
  });
}

// Скопление: стопка карточек с числом музеев под ней.
function clusterIcon(cluster) {
  var n = cluster.getChildCount();
  return L.divIcon({
    className: 'opa-cluster' + (cluster.getAllChildMarkers().some(pin => pin.options.museum.onShow) ? ' has-shows' : ''),
    html: '<span class="cl-stack">' +
            '<span class="cl cl-2"></span><span class="cl cl-1"></span>' +
            '<span class="cl cl-0">' + n + '</span>' +
          '</span><span class="pin-stem"></span><span class="pin-dot"></span>',
    iconSize: [46, 38],
    iconAnchor: [23, 38]
  });
}

// «Побывал 5 раз», а не «Побывал: 5 походов». Слово «поход» в подписи
// резало слух: в музей не ходят походом, туда заходят. «Однажды» вместо
// «1 раз» — так говорят. Та же фраза собирается питоном в карточке
// (been_phrase), и держать их надо одинаковыми.
function beenPhrase(n) {
  if (n === 1) return 'Побывал однажды';
  var d = n % 10, h = n % 100;
  var w = (d >= 2 && d <= 4 && (h < 10 || h >= 20)) ? 'раза' : 'раз';
  return 'Побывал ' + n + ' ' + w;
}

// Карточка музея над меткой. На телефоне карта узкая, а в верхних углах
// стоят кнопки — слева «+ / −», справа выбор подложки. Карточка шириной
// во всю карту залезала под них, и начало названия пряталось за «+», а
// крестик закрытия уезжал за край. Теперь карточка не шире промежутка
// между кнопками, и при открытии карта сдвигается так, чтобы кнопки её
// не накрывали.
// Место под кнопки в углах вместе с отступом от края карты: слева
// «+ / −» (44 px), справа выбор подложки (58 px), и ещё немного воздуха.
var POPUP_LEFT = 52, POPUP_RIGHT = 66;
function popupOptions() {
  var w = map ? map.getSize().x : 400;
  var room = w - POPUP_LEFT - POPUP_RIGHT - 28;   // 28 — поля внутри карточки
  return {
    maxWidth: Math.max(150, Math.min(280, room)),
    minWidth: Math.max(120, Math.min(180, room)),
    autoPanPaddingTopLeft: L.point(POPUP_LEFT, 10),
    autoPanPaddingBottomRight: L.point(POPUP_RIGHT, 10),
    className: 'opa-popup'
  };
}
function addMarkers() {
  // Музеи одного города накладывались друг на друга: до Лувра нельзя было
  // дотянуться мышью из-за д’Орсе. Теперь близкие метки собираются в одну,
  // а при приближении расходятся сами.
  // Если библиотека группировки не доехала с CDN, метки всё равно должны
  // появиться: L.layerGroup поддерживает те же addLayer / removeLayer /
  // hasLayer, которыми пользуется остальной код, только без скоплений.
  clusterGroup = (typeof L.markerClusterGroup === 'function')
    ? L.markerClusterGroup({
        maxClusterRadius: 34,
        showCoverageOnHover: false,
        spiderfyOnMaxZoom: true,
        // Совпадающие точки разных площадок раскрываются веером на максимальном масштабе.
        iconCreateFunction: clusterIcon,
        spiderLegPolylineOptions: {weight: 1, opacity: 0.55}
      })
    : L.layerGroup();

  var group = [];
  MUSEUMS.forEach(function (m) {
    var marker = L.marker([m.lat, m.lon], {
      museum: m, icon: pinIcon(m),
      title: m.name + (m.place ? ', ' + m.place : '') + (m.venueOnly ? ' · Афиша' : ''),
      alt: m.name
    });
    clusterGroup.addLayer(marker);

    var word = m.count % 10 === 1 && m.count % 100 !== 11 ? 'картина'
             : (m.count % 10 >= 2 && m.count % 10 <= 4 && (m.count % 100 < 10 || m.count % 100 >= 20)) ? 'картины'
             : 'картин';

    var html = document.createElement('div');
    var title = document.createElement('b');
    title.textContent = m.name;
    html.appendChild(title);
    if (m.place && m.place !== m.name) {
      var place = document.createElement('div');
      place.className = 'popup-place';
      place.textContent = m.place + (m.approx ? ' — расположение приблизительное' : '');
      html.appendChild(place);
    }
    if (m.count) {
      var cnt = document.createElement('div');
      cnt.textContent = m.count + ' ' + word;
      html.appendChild(cnt);
    }
    if (m.visits) {
      var vs = document.createElement('div');
      vs.textContent = 'Автор ' + beenPhrase(m.visits).toLowerCase();
      html.appendChild(vs);
    }
    if (m.page) {
      var pg = document.createElement('a');
      pg.href = m.page;
      pg.className = 'popup-link popup-page';
      pg.textContent = 'Страница музея';
      html.appendChild(pg);
    }
    var link = document.createElement('a');
    link.href = '#museum-' + m.id;
    link.className = 'popup-link';
    link.textContent = 'Показать в списке';
    link.addEventListener('click', function (e) { e.preventDefault(); focusCard(m.id); });
    html.appendChild(link);

    marker.on('click', function () { highlightCard(m.id); explore.open(m, marker, html); });
    marker.on('keypress', function (e) {
      if (e.originalEvent.key === 'Enter') marker.fire('click');
    });
    markers[m.id] = marker;
    group.push(marker);
  });

  map.addLayer(clusterGroup);
  if (group.length) map.fitBounds(L.featureGroup(group).getBounds().pad(0.1));
}

// Метка выделенного музея подсвечивается вместе с карточкой в списке.
function markMarkerActive(id) {
  Object.keys(markers).forEach(function (key) {
    var el = markers[key].getElement();
    if (el) el.classList.toggle('active', key === id);
  });
}

// ------------------------------------------------ связь списка и карты
function highlightCard(id) {
  document.querySelectorAll('.museum-card.active').forEach(function (c) { c.classList.remove('active'); });
  var card = document.getElementById('museum-' + id);
  if (card) card.classList.add('active');
  markMarkerActive(id);
}

function focusCard(id) {
  if (document.querySelector('.map-shell.fullscreen')) toggleMapFullscreen(document.querySelector('.map-expand'));
  highlightCard(id);
  var card = document.getElementById('museum-' + id);
  if (!card) return;
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  card.scrollIntoView({behavior: reduce ? 'auto' : 'smooth', block: 'center'});
}

function focusMuseum(id) {
  highlightCard(id);
  var marker = markers[id];
  if (!map || !marker || !clusterGroup.hasLayer(marker)) return;
  markMarkerActive(id);
  if (window.matchMedia('(max-width: 1000px)').matches) {
    document.querySelector('.map-shell').scrollIntoView({block: 'center'});
  }

  var show = function () {
    markMarkerActive(id);        // после раскрытия скопления элемент метки новый
    if (clusterGroup.hasLayer(marker) && document.getElementById('museum-' + id).classList.contains('active')) {
      marker.fire('click');
    }
  };

  // Метка может быть спрятана внутри скопления — сначала раскрываем его,
  // иначе openPopup сработает вхолостую и музей останется ненайденным.
  if (clusterGroup && clusterGroup.hasLayer(marker) && clusterGroup.zoomToShowLayer) {
    clusterGroup.zoomToShowLayer(marker, show);
    return;
  }
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) map.setView(marker.getLatLng(), Math.max(map.getZoom(), 9));
  else map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 9), {duration: 0.8});
  show();
}

function toggleMuseumPosts(btn, id) {
  var list = document.getElementById('posts-' + id);
  if (!list) return;
  var open = !list.hasAttribute('hidden');
  if (open) {
    list.setAttribute('hidden', '');
    btn.textContent = 'Список картин ▾';
  } else {
    list.removeAttribute('hidden');
    btn.textContent = 'Свернуть ▴';
  }
  btn.setAttribute('aria-expanded', open ? 'false' : 'true');
}

function toggleMapFullscreen(btn) {
  var shell = document.querySelector('.map-shell');
  if (!shell) return;
  var on = shell.classList.toggle('fullscreen');
  btn.setAttribute('aria-label', on ? 'Свернуть карту' : 'Развернуть карту');
  btn.title = btn.getAttribute('aria-label');
  btn.textContent = on ? '✕' : '⛶';
  document.body.style.overflow = on ? 'hidden' : '';
  if (map) setTimeout(function () { map.invalidateSize(); }, 250);
}

// ------------------------------------------------ поиск и сортировка
function plural(n, one, few, many) {
  var n10 = n % 10, n100 = n % 100;
  if (n10 === 1 && n100 !== 11) return one;
  if (n10 >= 2 && n10 <= 4 && (n100 < 10 || n100 >= 20)) return few;
  return many;
}

function applyMuseumFilter() {
  var query = document.getElementById('museum-search').value.toLowerCase().trim();
  var shown = 0, add = [], remove = [];
  document.querySelectorAll('.museum-card').forEach(function (card) {
    var match = (!query || card.dataset.search.includes(query)) && explore.matches(card);
    if (card.hidden !== !match) card.hidden = !match;
    if (match) shown++;
    // метки на карте фильтруются вместе со списком: убирать их надо из
    // группы скоплений, а не с карты — иначе счётчик на стопке соврёт
    var marker = markers[card.dataset.id];
    if (marker && clusterGroup) {
      if (match && !clusterGroup.hasLayer(marker)) add.push(marker);
      else if (!match && clusterGroup.hasLayer(marker)) remove.push(marker);
    }
  });
  var counter = document.getElementById('museum-found');
  if (remove.length) {
    if (clusterGroup.removeLayers) clusterGroup.removeLayers(remove);
    else remove.forEach(function (m) {clusterGroup.removeLayer(m);});
  }
  if (add.length) {
    if (clusterGroup.addLayers) clusterGroup.addLayers(add);
    else add.forEach(function (m) {clusterGroup.addLayer(m);});
  }
  explore.count(shown, counter, query);
  var empty = document.getElementById('museums-empty');
  if (empty) empty.hidden = shown !== 0;
}

function sortMuseums(mode) {
  var list = document.getElementById('museum-list');
  var cards = Array.prototype.slice.call(list.querySelectorAll('.museum-card'));
  cards.sort(function (a, b) {
    // Без точки на карте — всегда в конце, при любом порядке.
    var off = (a.dataset.mapped === '0') - (b.dataset.mapped === '0');
    if (off) return off;
    if (mode === 'distance') return Number(a.dataset.distance) - Number(b.dataset.distance) || a.dataset.name.localeCompare(b.dataset.name, 'ru');
    if (mode === 'name') return a.dataset.name.localeCompare(b.dataset.name, 'ru');
    if (mode === 'country') {
      var ca = a.dataset.country || 'яяя', cb = b.dataset.country || 'яяя';
      return ca.localeCompare(cb, 'ru') || a.dataset.name.localeCompare(b.dataset.name, 'ru');
    }
    return (+b.dataset.count) - (+a.dataset.count) || a.dataset.name.localeCompare(b.dataset.name, 'ru');
  });
  var frag = document.createDocumentFragment();
  cards.forEach(function (c) { frag.appendChild(c); });
  list.insertBefore(frag, document.getElementById('museums-empty'));
  if (mode !== 'distance') try { localStorage.setItem('museumSort', mode); } catch (e) {}
}

document.addEventListener('DOMContentLoaded', function () {
  explore.prepare();
  initMap();
  explore.setup();

  // Пришли по ссылке museums.html#museum-… со страницы картины или из описи:
  // подсвечиваем нужный музей и подводим к нему карту.
  if (location.hash.indexOf('#museum-') === 0) {
    var wanted = decodeURIComponent(location.hash.slice(8));
    setTimeout(function () {
      focusCard(wanted);
      if (markers[wanted]) focusMuseum(wanted);
    }, 400);
  }

  var search = document.getElementById('museum-search');
  if (search) {
    var timer = null;
    search.addEventListener('input', function (e) {
      clearTimeout(timer);
      timer = setTimeout(applyMuseumFilter, 120);
    });
  }

  var sort = document.getElementById('museum-sort');
  if (sort) {
    var savedSort = null;
    try { savedSort = localStorage.getItem('museumSort'); } catch (e) {}
    if (['count','name','country'].includes(savedSort)) { sort.value = savedSort; sortMuseums(savedSort); }
    sort.addEventListener('change', function () { explore.stopNear(); sortMuseums(this.value); applyMuseumFilter(); });
  }

  // Клик по карточке ведёт к метке. Ссылки внутри карточки не перехватываем.
  document.getElementById('museum-list').addEventListener('click', function (e) {
    if (e.target.closest('a, button, summary, details')) return;
    var card = e.target.closest('.museum-card');
    if (card && card.dataset.mapped === '1') focusMuseum(card.dataset.id);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape' || document.getElementById('museum-sheet').open) return;
    var shell = document.querySelector('.map-shell.fullscreen');
    if (shell) toggleMapFullscreen(document.querySelector('.map-expand'));
  });
});
"""


def visit_order(v):
    """Порядок походов: по дате посещения, а не по дате записи."""
    d = (v.get("visited") or "").split(".")
    return f"{d[2]}-{int(d[1]):02d}-{int(d[0]):02d}" if len(d) == 3 else (v.get("date") or "")


def visit_link(v, where=""):
    """Строка похода в карточке места: дата и название страницей.
    where — город, если выставка шла не здесь (в карточке музея-участника)."""
    name = (v.get("title") or v.get("place") or "Посещение").strip()
    when = v.get("visited") or ""
    tag = f"{visit_kind_label(v.get('kind') or '')}, {where}" if where else visit_kind_label(v.get("kind") or "")
    return (f'<li><a href="{h(v.get("filename", ""))}">'
            f'<span class="visit-when">{h(when)}</span> {h(name)}'
            f'<span class="visit-tag">{h(tag)}</span></a></li>')


# ======================================================================
#                  РАЗБОР ПОЛЁТОВ:  generate_map.py --check
# ======================================================================
#
# Метка встала не туда — обычное дело: геокодер отдаёт одноимённое
# заведение в другом городе, кофейню в вестибюле музея или просто центр
# города. Часть таких находок сборка отбрасывает сама (см. accept), но
# всё поймать нельзя, а глазами 60 меток не пересмотришь.
#
#     python generate_map.py --check
#
# Отчёт ничего не меняет: он только показывает, на что посмотреть, и
# пишет готовые строки для museum_overrides.json. Сеть нужна лишь для
# проверки ссылок на сайты музеев (--no-sites — без неё).


def city_named(city, display_name):
    """Есть ли город из названия музея в найденном адресе.

    Сверяем нестрого: «Нортхемптон» и «Нортгемптон» — один город, а
    «Хайдексбург» и «Rudolstadt» — нет. Строгое сравнение ругалось бы
    на каждую вторую метку.
    """
    if not city or not display_name:
        return True
    def norm(s):
        return re.sub(r'[^а-яa-z]', '', (s or '').lower().replace('ё', 'е'))

    def close(a, b):
        """Похожи ли два названия. «Псков» и «Псковская» — нет: иначе
        музей, уехавший в Опочку Псковской области, сошёл бы за свой."""
        if not a or not b:
            return False
        if a == b:
            return True
        if (a in b or b in a) and abs(len(a) - len(b)) <= 2:
            return True
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.82

    want = norm(city)
    if not want:
        return True
    for part in display_name.split(','):
        if close(want, norm(part)):
            return True
        for word in part.split():
            if close(want, norm(word)):
                return True
    return False


def map_warnings(museums, cache, overrides):
    """Метки, на которые стоит посмотреть. Сеть не нужна: судим по тому,
    что уже записано в кэше координат.

    Возвращает список пар (название музея, что не так).
    """
    out = []
    points = []
    for museum in sorted(museums):
        manual = overrides.get(museum) or {}
        if manual.get('skip'):
            continue
        loc = cache.get(museum)
        if not loc:
            continue        # про «не нашлось» пишет сама сборка, отдельной строкой
        if 'lat' in manual and 'lon' in manual:
            # Метка поставлена руками — обсуждать нечего. В список точек
            # всё же кладём: двойники ищутся и среди таких.
            points.append((museum, {'lat': float(manual['lat']), 'lon': float(manual['lon'])}))
            continue
        kind = loc.get('kind', '')
        name = (loc.get('display_name') or '').strip()
        if odd_kind(kind):
            cls = kind.partition('=')[0]
            if cls == 'highway':
                what = "нашлась улица, а не здание — метка стоит посреди неё"
            elif cls in CITY_CLASSES:
                what = f"нашёлся только город или район («{name[:40]}») — метка не на здании"
            else:
                what = f"нашлось «{name[:60]}» ({kind}) — это не музей"
            out.append((museum, what))
        elif (not (manual.get('address') or '').strip()
              and not (loc.get('source') or '').startswith('wikidata')
              and not city_named(museum_city(museum, manual), name)):
            out.append((museum, f"города «{museum_city(museum, manual)}» нет "
                                f"в найденном адресе ({name[:60]})"))
        if loc.get('precision') == 'approx':
            out.append((museum, "метка приблизительная — поставлена по городу"))
        if loc.get('lat') is not None:
            points.append((museum, loc))

    # Две метки в одной точке — обычно один и тот же дом, записанный
    # в постах по-разному: на карте они наложатся друг на друга.
    for i, (m1, l1) in enumerate(points):
        for m2, l2 in points[i + 1:]:
            try:
                if distance_km(l1, l2) < 0.05:
                    out.append((m1, f"стоит ровно там же, где «{m2}»"))
            except (KeyError, TypeError, ValueError):
                continue
    return out


# Заголовки браузера. Половина музейных сайтов стоит за Cloudflare и
# отвечает роботу 403, хотя в браузере открывается: без этих заголовков
# проверка ругалась бы на исправные ссылки.
BROWSER_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'ru,en;q=0.8',
}

# Ответы, которые говорят «я живой, но роботу не отвечаю». Ссылка при
# этом рабочая: в браузере такая страница открывается.
NOT_FOR_ROBOTS = {401, 402, 403, 405, 406, 409, 418, 429, 503}


def open_site(url, timeout, insecure=False):
    """Открывает страницу как браузер. Возвращает конечный адрес."""
    ctx = None
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
    with opener.open(urllib.request.Request(url, headers=BROWSER_HEADERS),
                     timeout=timeout) as resp:
        resp.read(2048)      # немного тела: убедиться, что страница отдаётся
        return resp.geturl()


def check_site(url, timeout=20):
    """Проверяет ссылку «Сайт музея».

    Возвращает (состояние, пояснение):
      'ok'      — открылась и осталась на своём домене;
      'bad'     — ссылка не работает: нет такого адреса, 404, сертификат
                  выписан на чужое имя, уводит на другой домен;
      'unknown' — проверить не вышло не по вине ссылки. Так отвечают сайты
                  за Cloudflare (403, 429), медленные сайты и сайты
                  с российскими сертификатами Минцифры: в хранилище
                  Python такого корня нет, а в браузере они открываются.

    Различать это важнее, чем кажется: если валить всё в одну кучу,
    в отчёте будет тринадцать «битых» ссылок, из которых не работает
    одна, и читать его перестанут.
    """
    def host_of(link):
        return re.sub(r'^www\.', '', urllib.parse.urlsplit(link).netloc.lower())

    try:
        final = open_site(url, timeout)
    except urllib.error.HTTPError as e:
        if e.code in NOT_FOR_ROBOTS:
            return 'unknown', f"сайт отвечает, но не пускает проверку ({e.code})"
        if e.code in (404, 410):
            return 'bad', f"страницы нет ({e.code})"
        return 'unknown', f"ответ {e.code}"
    except ssl.SSLCertVerificationError as e:
        reason = getattr(e, 'verify_message', '') or str(e)
        if 'Hostname mismatch' in str(e):
            return 'bad', ("сертификат выписан на другое имя — в браузере "
                           "будет предупреждение, поищите правильный адрес")
        try:
            open_site(url, timeout, insecure=True)
        except Exception:
            return 'bad', f"сертификат не проверился и сайт не ответил ({reason})"
        return 'unknown', ("сертификат не проверился хранилищем Python: либо "
                           "сайт отдаёт неполную цепочку, либо корень не оттуда "
                           "(российские сертификаты Минцифры). В браузере открывается")
    except (socket.timeout, TimeoutError):
        return 'unknown', "не ответил вовремя"
    except urllib.error.URLError as e:
        why = e.reason
        if isinstance(why, (socket.timeout, TimeoutError)):
            return 'unknown', "не ответил вовремя"
        if isinstance(why, ssl.SSLError):
            return 'unknown', f"не удалось договориться о шифровании ({why})"
        if isinstance(why, socket.gaierror):
            return 'bad', "такого домена нет"
        return 'bad', f"не открывается ({why})"
    except Exception as e:
        return 'unknown', f"проверить не вышло ({e})"

    if host_of(final) and host_of(final) != host_of(url):
        return 'bad', f"уводит на другой адрес — обновите ссылку: {final}"
    return 'ok', ""

def check_map(sites=True):
    """Отчёт о метках и ссылках. Ничего не меняет и не пересобирает."""
    museums_dict, _ = collect_places()
    if museums_dict is None:
        return 0
    cache = load_cache()
    overrides = load_overrides()
    museums = sorted(museums_dict.keys())

    print("\n════════ ПРОВЕРКА КАРТЫ ════════")

    missing = [m for m in museums
               if not cache.get(m) and not (overrides.get(m) or {}).get('skip')]
    if missing:
        print(f"\nБез координат: {len(missing)}. Впишите их в {OVERRIDES_FILE}:")
        for m in missing:
            print(f'    "{m}": {{"lat": 0.0, "lon": 0.0}},')

    warnings = map_warnings(museums, cache, overrides)
    if warnings:
        print(f"\nПосмотрите на эти метки ({len(warnings)}):")
        for museum, why in warnings:
            print(f"  • {museum}\n      {why}")
        print("\nЕсли метка и правда не там, поправьте её в "
              f"{OVERRIDES_FILE} — справочник всегда главнее найденного:")
        print('    "Название музея как в посте": {"lat": 48.8606, "lon": 2.3376},')
        print('    ... или подсказкой, по чему искать:')
        print('    "Название музея как в посте": {"query": "Musée du Louvre"},')
        print('    "Название музея как в посте": {"address": "Rue de Rivoli, Paris"},')
        print("  и запустите generate_map.py заново: подсказка изменилась — "
              "музей ищется снова.")
    else:
        print("\nМетки: ничего подозрительного")

    bad_links = 0
    if sites:
        linked = [(m, place_site(overrides.get(m), cache.get(m))) for m in museums]
        linked = [(m, s) for m, s in linked if s]
        print(f"\nСсылки «Сайт музея»: проверяю {len(linked)}…")
        broken, unclear = [], []
        for museum, url in linked:
            state, why = check_site(url)
            if state == 'bad':
                broken.append((museum, url, why))
            elif state == 'unknown':
                unclear.append((museum, url, why))
        bad_links = len(broken)
        if broken:
            print(f"\n  Не работают ({len(broken)}) — это надо поправить:")
            for museum, url, why in broken:
                print(f"  ✗ {museum}\n      {url}\n      {why}")
        if unclear:
            print(f"\n  Проверить не вышло ({len(unclear)}) — скорее всего, "
                  f"ссылки в порядке, загляните глазами:")
            for museum, url, why in unclear:
                print(f"  ? {museum}\n      {url}\n      {why}")
        if not broken:
            print("  Нерабочих ссылок нет")
        no_site = [m for m in museums
                   if not place_site(overrides.get(m), cache.get(m))
                   and not (overrides.get(m) or {}).get('skip')]
        if no_site:
            print(f"\nБез ссылки на сайт: {len(no_site)} "
                  f'(необязательно; добавляется полем "site" в {OVERRIDES_FILE})')
        print("Ссылки из постов (источники картин, страницы выставок): python check_links.py")

    total = len(missing) + len(warnings) + bad_links
    print(f"\nИтого поводов посмотреть: {total}\n")
    return total


def collect_places():
    """Места для карты: собрания из постов о картинах и места из походов.

    Вынесено отдельно, чтобы тем же списком мог пользоваться разбор
    полётов (--check), не собирая страницу заново.

    Возвращает (museums_dict, visits_dict); (None, None) — если базы нет.
    """
    if not os.path.exists(META_FILE):
        logger.error(f"Файл {META_FILE} не найден!")
        return None, None

    with open(META_FILE, "r", encoding="utf-8") as f:
        all_posts = json.load(f)

    logger.info(f"Загружено {len(all_posts)} постов")

    museums_dict = defaultdict(list)
    for p in all_posts:
        museum = p.get("museum", "")
        if museum:
            museums_dict[museum].append(p)

    # Места из постов о походах — такие же точки на карте, как собрания
    # картин: где-то есть и работы, и посещение, где-то только посещение.
    # Раньше выставочный зал, в котором нет ни одной работы из собрания,
    # на карте не появлялся вовсе, и со страницы похода некуда было пойти.
    all_visits = []
    if os.path.exists(VISITS_FILE):
        try:
            with open(VISITS_FILE, encoding="utf-8") as f:
                all_visits = json.load(f)
        except Exception as e:
            logger.warning(f"Посещения не прочитались: {e}")
    place_map = visit_places(all_visits, list(museums_dict.keys()))
    visits_dict = defaultdict(list)
    for v in all_visits:
        key = place_map.get((v.get("place") or "").strip())
        if not key:
            continue
        visits_dict[key].append(v)
        museums_dict[key]          # defaultdict: место без картин тоже нужно
    for key in visits_dict:
        visits_dict[key].sort(key=lambda x: visit_order(x), reverse=True)

    logger.info(f"Найдено {len(museums_dict)} мест"
                + (f", из них по посещениям {len(visits_dict)}" if visits_dict else ""))
    return museums_dict, visits_dict


def load_cache():
    """Кэш координат: что уже находили прежде."""
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def load_overrides(quiet=False):
    """Ручной справочник музеев. Служебные ключи с подчёркиванием — пояснения."""
    if not os.path.exists(OVERRIDES_FILE):
        return {}
    with open(OVERRIDES_FILE, "r", encoding="utf-8") as f:
        overrides = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    if not quiet:
        logger.info(f"Ручной справочник: {len(overrides)} записей")
    return overrides


def map_exhibitions(museums, offline=False):
    """Карточки настоящих собраний и самостоятельные точки выставочных площадок."""
    from sitebuild.afisha import load_afisha_catalog, _afisha_favorite_key
    from sitebuild.exhibition_map import prepare
    rows = load_afisha_catalog()[0]
    links, venues = prepare(rows, museums, offline=offline, remember=True)
    events = defaultdict(list)
    for item in sorted(rows, key=lambda it: it["end"]):
        name = links.get(item["id"])
        if name:
            events[slugify(name)].append({
                **{k: item[k] for k in ("id", "title", "venue", "start", "end")},
                "key": _afisha_favorite_key(item["id"]),
            })
    return events, venues


def generate_museums_page(retry_failed=False, offline=False):
    museums_dict, visits_dict = collect_places()
    if museums_dict is None:
        return

    cache = load_cache()
    overrides = load_overrides()

    logger.info("🔍 Координаты музеев...")
    if retry_failed:
        logger.info("   (--regeocode: заново ищем музеи без координат)")
    if offline:
        logger.info("   (--no-geocode: в сеть не ходим, берём только готовое)")
    geo_stats = {}
    t0 = time.time()
    locations = {}
    not_found = []
    from sitebuild.venues import retry_due, verify_website
    for museum in sorted(museums_dict.keys()):
        retry = retry_failed or (not offline and museum in cache and cache[museum] is None
                                 and retry_due('collection ' + museum))
        result = geocode(museum, cache, overrides=overrides,
                         retry_failed=retry, offline=offline, stats=geo_stats)
        if result:
            fresh = enrich(museum, result, overrides.get(museum), offline=offline)
            if not offline and not (overrides.get(museum) or {}).get('site'):
                verify_website(result, fresh=fresh)
            if fresh:
                geo_stats['details'] = geo_stats.get('details', 0) + 1
            city, country = museum_place(museum, overrides.get(museum), result)
            locations[museum] = {
                'lat': result['lat'],
                'lon': result['lon'],
                'city': city,
                'country': country,
                'precision': result.get('precision', 'exact'),
            }
        elif not (overrides.get(museum) or {}).get('skip'):
            not_found.append(museum)

    # Страна по соседям: если у музея адрес без страны (Викиданные отдают
    # одно название), а в том же городе есть другой музей со страной —
    # берём её оттуда. Остальным страну можно вписать в справочник.
    by_city = {}
    for loc in locations.values():
        if loc['city'] and loc['country']:
            by_city.setdefault(loc['city'], loc['country'])
    for loc in locations.values():
        if loc['city'] and not loc['country']:
            loc['country'] = by_city.get(loc['city'], '')

    write_generated(CACHE_FILE, json.dumps(cache, ensure_ascii=False, indent=2))

    lookups = geo_stats.get('lookup', 0) + geo_stats.get('details', 0)
    from_cache = geo_stats.get('cache', 0) + geo_stats.get('cache_empty', 0) + geo_stats.get('override', 0)
    logger.info(f"   Готово за {time.time() - t0:.1f} с: из кэша и справочника {from_cache}, "
                f"запросов в сеть {lookups}")
    if lookups == 0:
        logger.info("   В сеть не ходили — всё было готово")
    
    # Выставки, которые музей делал вместе с другими и которые шли не у
    # него. Метка такой выставки стоит там, где она шла (выставка МРИ
    # «Митрополичье варенье» — в Ростове), а в карточке музея-участника
    # она строкой с городом: видно, куда музей возил выставку.
    away = defaultdict(list)
    for venue, been_here in visits_dict.items():
        for v in been_here:
            for _, card in visit_organizers(v.get("place") or "", list(museums_dict.keys())):
                if card and card != venue and card in museums_dict:
                    away[card].append((v, venue))

    # ---------------------------------------------------------- карточки
    from sitebuild.passport_ids import get_passport_id, registry_aliases
    events, venues = map_exhibitions(museums_dict, offline)
    # Не засоряем кэш музеев и не создаём ссылки на несуществующие страницы.
    for key, venue in venues.items():
        museums_dict[key] = []
        locations[key] = venue
        overrides[key] = venue
    cards = []
    map_data = []
    found_locations = 0
    countries = set()

    # Места без точки на карте («Частная коллекция», «Неизвестно где») — в
    # конце: список стоит рядом с картой, и первой шла карточка, которую на
    # карте не найти.
    def on_map(name):
        loc = locations.get(name, {})
        return loc.get('lat') is not None and loc.get('lon') is not None
    for museum, posts in sorted(museums_dict.items(),
                                key=lambda kv: (not on_map(kv[0]), -len(kv[1]),
                                                -len(visits_dict.get(kv[0], [])), kv[0].lower())):
        been = visits_dict.get(museum, [])
        loc = locations.get(museum, {})
        city = loc.get('city', '')
        country = loc.get('country', '')
        lat, lon = loc.get('lat'), loc.get('lon')
        approx = loc.get('precision') == 'approx'
        museum_id = slugify(museum)
        title = venues[museum]["name"] if museum in venues else museum

        if on_map(museum):
            found_locations += 1
        if country:
            countries.add(country)

        posts_sorted = sorted(posts, key=lambda x: x.get('date', ''), reverse=True)

        # Мозаика миниатюр — главное, что оживляет список: раньше карточка
        # музея была просто текстовым перечнем ссылок.
        from sitebuild.media_variants import variant
        thumbs = []
        for post in posts_sorted:
            src = (post.get('thumbs') or post.get('images') or [None])[0]
            if src:
                alt = f"{post.get('artist','')} — {post.get('title','')}"
                thumbs.append((variant(src, '.mini.webp') or src, post['filename'], alt))
            if len(thumbs) >= 6:
                break
        extra = len(posts_sorted) - len(thumbs)
        thumbs_html = "".join(
            f'<a class="museum-thumb" href="{h(fn)}" title="{h(alt)}">'
            f'<img src="{h(src)}" alt="{h(alt)}" width="62" height="62" loading="lazy" decoding="async"></a>'
            for src, fn, alt in thumbs
        )
        if extra > 0:
            thumbs_html += f'<span class="museum-thumb museum-thumb-more">+{extra}</span>'
        thumbs_block = f'<div class="museum-thumbs">{thumbs_html}</div>' if thumbs_html else ""

        posts_html = "".join(
            f'<li><a href="{h(post["filename"])}">{h(post.get("artist",""))} — {h(post.get("title",""))}</a></li>'
            for post in posts_sorted
        )

        loc_line = ", ".join(x for x in (city, country) if x)
        if not loc_line:
            # Координат нет, а город известен — пишем хотя бы его:
            # «Париж — нет на карте» понятнее, чем просто «нет на карте».
            loc_line = museum_city(museum, overrides.get(museum))

        if on_map(museum):
            approx_note = ' <span class="approx-note">(приблизительно)</span>' if approx else ""
            location_html = (f'<p class="museum-location"><span class="icon-location" aria-hidden="true"></span> '
                             f'{h(loc_line)}{approx_note}</p>')
        elif loc_line:
            location_html = (f'<p class="museum-location museum-nomap">{h(loc_line)} — нет на карте</p>')
        else:
            location_html = '<p class="museum-location museum-nomap">Нет на карте</p>'

        search_blob = " ".join([title, city, country,
                                *[it["venue"] + " " + it["title"] for it in events.get(museum_id, [])],
                                place_address(overrides.get(museum), cache.get(museum))]
                               + [(v.get("title") or v.get("place") or "") for v in been]).lower()

        # Адрес и сайт — из ручного справочника, а чего там нет — найденное
        # сборкой само (см. enrich). По названию адрес сайта не угадываем.
        address = place_address(overrides.get(museum), cache.get(museum))
        address_html = (f'<p class="museum-address">{h(address)}</p>') if address else ""
        site = place_site(overrides.get(museum), cache.get(museum))
        site_html = (f'<p class="museum-site"><a href="{h(site)}" target="_blank" rel="noopener">'
                     f'Сайт музея ↗</a></p>') if site else ""
        mapped = "1" if on_map(museum) else "0"

        # Необязательные строки (адрес, сайт, миниатюры) собираем списком и
        # пустые выбрасываем: иначе в разметку попадают строки из одних
        # пробелов — валидатор их справедливо ругает.
        # Побывал: походы в это место. Отдельным блоком, а не вперемешку
        # с картинами — это разные вещи: там работы собрания, здесь свои
        # снимки из зала.
        visits_html = ""
        if been:
            visits_html = (f'<div class="museum-visits"><h4>Автор {been_phrase(len(been)).lower()}</h4>'
                           f'<ul class="museum-visit-list">{"".join(visit_link(v) for v in been)}</ul></div>')
        if away.get(museum):
            elsewhere = sorted(away[museum], key=lambda pair: visit_order(pair[0]), reverse=True)
            where = {venue: (locations.get(venue) or {}).get('city') or museum_city(venue, overrides.get(venue))
                     for _, venue in elsewhere}
            other_city = city and all(c and c != city for c in where.values())
            visits_html += (f'<div class="museum-visits museum-away"><h4>'
                            f'{"Выставки в других городах" if other_city else "Выставки в других музеях"}</h4>'
                            f'<ul class="museum-visit-list">'
                            + "".join(visit_link(v, where[venue] or venue) for v, venue in elsewhere)
                            + '</ul></div>')

        # Число на значке — работы собрания; если их нет, а поход был,
        # показываем походы: пустой ноль на карточке ничего не объясняет.
        badge = len(posts) if posts else len(been)
        badge_class = "museum-badge" if posts else "museum-badge museum-badge-visit"
        badge_title = "работ в собрании" if posts else "посещений"

        posts_block = ""
        if posts:
            posts_block = (
                f'  <button type="button" class="museum-toggle" aria-expanded="false" aria-controls="posts-{museum_id}"'
                f' onclick="toggleMuseumPosts(this, \'{museum_id}\')">Список картин ▾</button>\n'
                f'  <ul class="museum-posts-list" id="posts-{museum_id}" hidden>{posts_html}</ul>')

        # У места есть своя страница (у всех, кроме частных собраний):
        # там картины, походы, адрес и кусок карты. Отдельной строкой, а не
        # ссылкой в названии: клик по карточке ведёт к метке на карте, и
        # название-ссылка уводило бы со страницы вместо этого.
        page = "" if museum in venues or (overrides.get(museum) or {}).get('skip') else museum_page(museum)
        page_html = (f'<p class="museum-page-more"><a class="museum-page-link" href="{h(page)}">'
                     f'Страница музея →</a></p>') if page else ""
        passport = get_passport_id("museums", museum) if page else ""
        if museum in venues:
            passport = museum_id
            badge, badge_title = "Афиша", "Выставочная площадка"
        works = " ".join(str(p["id"]) for p in posts if p.get("id"))
        card_lines = [
            f'<article class="museum-card" id="museum-{museum_id}" data-id="{museum_id}"',
            f'         data-search="{h(search_blob)}" data-count="{len(posts)}"',
            f'         data-passport="{h(passport)}" data-works="{h(works)}"'
            f'         data-visits="{len(been)}"',
            f'         data-name="{h(title.lower())}" data-country="{h(country.lower())}"',
            f'         data-mapped="{mapped}">',
            f'  <header class="museum-card-head"><h3>{h(typo_ru(title))}</h3>'
            f'<span class="{badge_class}" title="{badge_title}">{badge}</span></header>',
            f'  {location_html}',
            f'  {address_html}' if address_html else "",
            f'  {page_html}' if page_html else "",
            f'  {site_html}' if site_html else "",
            f'  {thumbs_block}' if thumbs_block.strip() else "",
            f'  {visits_html}' if visits_html else "",
            posts_block if posts_block else "",
            '</article>',
        ]
        cards.append("\n".join(line for line in card_lines if line))

        if on_map(museum):
            map_data.append({
                'id': museum_id, 'name': typo_ru(title), 'place': loc_line,
                'venueOnly': museum in venues,
                'lat': lat, 'lon': lon, 'count': len(posts),
                'visits': len(been), 'approx': approx, 'page': page,
                'photos': [{'src': variant(v['thumbs'][0], '.mini.webp') or v['thumbs'][0], 'href': v['filename'],
                            'alt': v.get('title') or museum} for v in been[:3]
                           if v.get('thumbs') and v.get('filename')] if not thumbs else [],
            })

    total_paintings = sum(len(v) for v in museums_dict.values())

    # Конфиг с ключами создаём один раз и больше не трогаем — иначе
    # пересборка сайта затирала бы вписанный ключ.
    config_path = os.path.join(OUTPUT_DIR, "map-config.js")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if not os.path.exists(config_path):
        write_generated(config_path, MAP_CONFIG_TEMPLATE)
        logger.info(f"Создан {config_path} — впишите туда ключ Яндекс.Карт")

    page_head = head_common(
        title="Карта собраний — Old Picture Art",
        description=f"{len(museums_dict)} собраний и выставочных залов Old Picture Art на карте мира.",
        canonical=f"{BASE_URL}/museums.html",
        # Leaflet и группировка меток — свои копии в docs/vendor, а не с
        # unpkg.com: карта не зависит от чужого сервера.
        extra='\n<link rel="stylesheet" href="vendor/leaflet/leaflet.css">'
              '\n<link rel="stylesheet" href="vendor/leaflet.markercluster/MarkerCluster.css">',
    )

    total_visits = sum(len(v) for v in visits_dict.values())
    stats = (f"<b>{len(museums_dict)}</b> {plural_ru(len(museums_dict), 'место', 'места', 'мест')} · "
             f"<b>{total_paintings}</b> {plural_ru(total_paintings, 'картина', 'картины', 'картин')} · "
             + (f"<b>{total_visits}</b> {plural_ru(total_visits, 'посещение', 'посещения', 'посещений')} · " if total_visits else "")
             + f"<b>{len(countries)}</b> {plural_ru(len(countries), 'страна', 'страны', 'стран')} · "
             f"{found_locations} на карте")

    html = f"""<!DOCTYPE html>
<html lang="ru" data-theme="light"><head>
{page_head}
<style>
{MUSEUMS_CSS}
</style>
</head><body class="museums-page">
<div class="map-topbar">
  {gallery_brand()}
  {theme_button('theme-toggle-inline')}
</div>

<header class="museums-hero">
  <p class="eyebrow">География</p>
  <h1>Карта собраний</h1>
  <p class="museums-stats">{stats}</p>
</header>

<div class="museums-toolbar">
  <label class="visually-hidden" for="museum-search">Поиск по музеям</label>
  <input type="search" id="museum-search" class="search-box" autocomplete="off"
         placeholder="Музей, город или страна…">
  <label class="visually-hidden" for="museum-sort">Сортировка</label>
  <select id="museum-sort" class="museum-sort">
    <option value="count">Сначала где больше картин</option>
    <option value="name">По названию</option>
    <option value="country">По стране</option>
  </select>
  <button type="button" class="map-chip" id="map-near" aria-pressed="false">
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 1v4m0 14v4M1 12h4m14 0h4"/></svg>
    Рядом со мной</button>
  <div class="map-filters" role="group" aria-label="Фильтры карты">
    <button class="map-chip" type="button" data-filter="shows" aria-pressed="false"><i class="show-dot"></i>Идут выставки</button>
    <button class="map-chip" type="button" title="Мои посещения из арт-паспорта" data-filter="been" aria-pressed="false">Был</button>
    <button class="map-chip" type="button" data-filter="want" aria-pressed="false">Хочу посетить</button>
    <button class="map-chip" type="button" data-filter="liked" aria-pressed="false">Есть любимые картины</button>
    <button class="map-chip" type="button" id="map-reset" hidden>Сбросить всё</button>
    <a class="map-passport" href="passport.html#museums">Арт-паспорт →</a>
  </div>
  <span id="map-notice" role="status" class="ym-hide-content"></span>
  <span id="museum-found" class="results-count" role="status" aria-live="polite"></span>
</div>

<section id="tour" class="ym-hide-content" aria-label="Маршрут по музеям" hidden></section>
<div class="museums-layout">
  <div class="museums-map-col">
    <div class="map-shell">
      <div class="map-area" hidden>
        <button type="button" class="map-chip" id="map-here">Искать в этой области</button>
        <button type="button" class="map-chip" id="map-anywhere" hidden>Везде</button>
        <span id="area-count" role="status"></span>
      </div>
      <div id="map"></div>
      <button type="button" class="map-expand" onclick="toggleMapFullscreen(this)"
              aria-label="Развернуть карту" title="Развернуть карту">⛶</button>
    </div>
  </div>
  <div class="museums-list-col" id="museum-list">
    <!-- Заголовок списка: на экране он не нужен — и так видно, что это
         список, — но без него чтение с экрана шло с h1 сразу на h3, и
         структура страницы выглядела дырявой. -->
    <h2 class="visually-hidden">Собрания на карте</h2>
{chr(10).join(cards)}
    <p class="no-results" id="museums-empty" hidden>Ничего не найдено.</p>
  </div>
</div>

<dialog id="museum-sheet" aria-labelledby="sheet-name">
  <div class="sheet-bar"><span aria-hidden="true"></span>
    <button type="button" aria-label="Закрыть карточку">×</button>
  </div>
  <div class="sheet-body"></div>
</dialog>
{scroll_top_button()}
<script src="vendor/leaflet/leaflet.js"></script>
<script src="vendor/leaflet.markercluster/leaflet.markercluster.js"></script>
<script src="map-config.js"></script>
{site_footer()}
{SCROLL_TOP_JS}
{COMMON_JS}
{CLOUD_JS}
<script src="passport-actions.js?v=20261229-1"></script>
<script>
const MAP_EVENTS = {script_json(events, ensure_ascii=False)};
const MUSEUM_ALIASES = {script_json(registry_aliases()["museums"], ensure_ascii=False)};
const MUSEUMS = {script_json(map_data, ensure_ascii=False)};
{MAP_LAYERS_JS}
{MUSEUMS_JS}
{Path(__file__).with_name("sitebuild").joinpath("map_explore.js").read_text(encoding="utf-8")}
</script>
</body></html>"""

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, "museums.html")
    write_generated(output_path, html)
    
    logger.info(f"✅ Карта собраний сохранена: {output_path}")
    logger.info(f"   Всего мест: {len(museums_dict)}")
    logger.info(f"   На карте: {found_locations}")
    approx = [m for m, l in locations.items() if l.get('precision') == 'approx']
    if approx:
        logger.info(f"   Приблизительно (по городу/стране): {len(approx)}")

    # Частные собрания метки не получают намеренно: адреса у них нет,
    # а Nominatim по запросу «Частная коллекция» находил магазин на
    # Волхонке. Раньше они попадали в общее «Не найдено», и строка
    # выглядела как шесть неполадок там, где неполадка одна.
    on_purpose = sum(1 for m in museums_dict
                     if (overrides.get(m) or {}).get('skip'))
    if on_purpose:
        logger.info(f"   Без метки намеренно (частные собрания): {on_purpose}")
    if not_found:
        logger.warning(f"   Без координат: {len(not_found)} — впишите их в {OVERRIDES_FILE}:")
        for m in not_found:
            logger.warning(f'     "{m}": {{"lat": 0.0, "lon": 0.0}},')
    else:
        logger.info("   Мест без координат нет")

    # Метки, которые стоит пересмотреть. Сеть для этого не нужна — судим
    # по тому, что уже записано, — поэтому проверяем на каждой сборке,
    # а не по особому ключу: молча кривая метка хуже лишней строчки.
    doubts = map_warnings(museums_dict.keys() - venues.keys(), cache, overrides)
    if doubts:
        logger.warning(f"   Посмотрите на метки ({len(doubts)}) — "
                       f"подробности: python generate_map.py --check")
        for museum, why in doubts:
            logger.warning(f"     • {museum}: {why}")


if __name__ == "__main__":
    import sys
    # --check       разбор полётов: что стоит не там и куда не ведут ссылки
    # --no-sites    при --check не ходить по ссылкам на сайты музеев
    # --regeocode   заново искать музеи, которые в прошлый раз не нашлись
    # --no-geocode  вообще не ходить в сеть, взять только готовые координаты
    if "--check" in sys.argv:
        check_map(sites="--no-sites" not in sys.argv)
    else:
        generate_museums_page(
            retry_failed="--regeocode" in sys.argv,
            offline="--no-geocode" in sys.argv,
        )
        print("\nГотово! Откройте docs/museums.html в браузере.")