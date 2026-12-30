"""Условия входа на конкретную выставку. Нет подтверждения — нет метки."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
from urllib.parse import urlsplit

from .catalog import valid_url
from .safety import write_generated

logger = logging.getLogger("build_site")

_FREE = re.compile(
    r"(?:вход(?: на выставку)? (?:бесплатный|свободный|бесплатно)|"
    r"(?:бесплатный|свободный) вход(?: на выставку)?|посещение выставки бесплатно)"
    r"(?: для всех(?: посетителей)?)?|"
    r"(?:free (?:entry|admission|exhibition)|(?:entry|admission|this exhibition) (?:is )?free)"
    r"(?: (?:for|to) (?:all|everyone|all visitors))?|"
    r"entrée (?:gratuite|libre)|accès libre|(?:freier eintritt|eintritt (?:frei|kostenlos))|"
    r"ingresso (?:gratuito|libero)|entrada (?:gratuita|libre(?: y gratuita)?)|acceso gratuito|"
    r"gratis toegang|toegang gratis|vrije toegang|fri entré|gratis adgang|"
    r"入場無料|観覧無料|入場料 無料|免费入场|免费参观|intrare liberă|entrada franca|"
    r"(?:стоимость (?:входного )?билета|цена билета|вход) 0 (?:рублей|руб|₽)|"
    r"(?:admission|entry) (?:[£€$]0(?:[.,]00)?|0 (?:eur|usd|gbp))"
)
_RESTRICTED = re.compile(
    r"\b(?:только|льгот\w*|для (?!всех\b)\w+|по (?:билет\w*|средам|воскресеньям)|"
    r"на открыти\w*|в день открытия|кроме|исключая|при покупк\w*|по регистрации|"
    r"кажд\w+ (?:перв\w+ |последн\w+ )?(?:понедельник|вторник|сред\w*|четверг|пятниц\w*|суббот\w*|воскресен\w*)|"
    r"по (?:понедельникам|вторникам|четвергам|пятницам|субботам|выходным)|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)days? only|on (?:mon|tues|wednes|thurs|fri|satur|sun)days?|"
    r"по предварительн\w*|для детей|детям|пенсионер\w*|студент\w*|"
    r"only|except|members?|under \d+|children|students?|on (?:the|weekends?|sundays?)|"
    r"with (?:a |an )?(?:ticket|museum|admission)|registration required|"
    r"réservé\w*|moins de|nur für|solo para|riservato|gratuito per|高校生以下)\b"
)
_PAID = re.compile(
    r"(?:\b[1-9]\d*(?:[.,]\d+)?\s*(?:₽|руб\b|рубл\w*|р\.|€|eur\b|usd\b|円|元)|"
    r"[€£$]\s*[1-9]\d*|вход платный|вход по билетам|стоимость входного билета [1-9]|"
    r"входит в стоимость|по (?:единому|входному) билету|included (?:in|with) (?:museum |general )?admission)"
)


def _line(text):
    return ' '.join(re.sub(r'[:–—]', ' ', text.casefold().replace('ё', 'е')).split()).strip(' .!。')


def manual_free(item):
    if item.get('free') is not None:
        return item['free'] is True
    return bool(_FREE.fullmatch(_line(item.get('note') or '')))


class _Page(HTMLParser):
    """Отделяем блоки текста от меню, подписок, подвала и встроенных скриптов."""
    _skip = {'nav', 'aside', 'footer', 'script', 'style', 'svg', 'noscript', 'template', 'form'}
    _blocks = {'div', 'p', 'li', 'br', 'section', 'article', 'h1', 'h2', 'h3', 'h4', 'tr', 'dt', 'dd'}

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.ld = False
        self.events = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self._skip:
            self.hidden += 1
        if tag == 'script':
            self.ld = 'application/ld+json' in (dict(attrs).get('type') or '').lower()
        if tag in self._blocks and not self.hidden:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in self._skip:
            self.hidden = max(0, self.hidden - 1)
        if tag == 'script':
            self.ld = False
        if tag in self._blocks and not self.hidden:
            self.parts.append('\n')

    def handle_data(self, text):
        if self.ld:
            try:
                self._events(json.loads(text))
            except (ValueError, RecursionError):
                pass
        elif not self.hidden:
            self.parts.append(' '.join(text.split()))

    def _events(self, obj):
        if isinstance(obj, list):
            for value in obj:
                self._events(value)
        elif isinstance(obj, dict):
            kind = obj.get('@type')
            if any(str(t).rsplit('/', 1)[-1] in ('ExhibitionEvent', 'Event', 'VisualArtsEvent')
                   for t in (kind if isinstance(kind, list) else [kind])):
                self.events.append(obj)
            for key in ('@graph', 'mainEntity', 'itemListElement', 'item'):
                self._events(obj.get(key))


def _name(value):
    return ' '.join(re.findall(r'\w+', str(value or '').casefold().replace('ё', 'е')))


def _offer(event):
    flag = str(event.get('isAccessibleForFree', '')).lower()
    offers = event.get('offers', [])
    offers = offers if isinstance(offers, list) else [offers]
    zero = False
    if flag == 'false':
        return 'paid'
    if _RESTRICTED.search(_line(str(event.get('description', '')))) and flag == 'true':
        return 'restricted'
    for offer in offers:
        if not isinstance(offer, dict):
            return 'unknown'
        prices = [str(offer[k]).strip() for k in ('price','lowPrice','highPrice') if k in offer]
        if any(not re.fullmatch(r'0+(?:[.,]0+)?', p) for p in prices):
            return 'paid'
        if _RESTRICTED.search(_line(str(offer))):
            return 'restricted'
        if 'price' in offer or 'highPrice' in offer:
            zero = True
    if flag == 'true' or (zero and len(offers) == 1 and
                          _line(str(offers[0].get('name', ''))) in ('', 'general admission', 'входной билет')):
        return 'free'
    return 'unknown'


def classify(item, page):
    """Строгое сопоставление со страницей события, без переходов на билетные агрегаторы."""
    if page.get('status') != 'доступна':
        return 'unavailable'
    final = urlsplit(page.get('final') or item['url'])
    if not final.path.strip('/') and not final.query:
        return 'unknown'
    parser = _Page()
    parser.feed(page.get('html') or page.get('text') or '')
    parser.close()
    names = {_name(item.get(field)) for field in ('title', 'title_orig')} - {''}
    title = ' ' + _name(page.get('title')) + ' '
    match = any(' ' + name + ' ' in title for name in names)
    results = set()
    for event in parser.events:
        if _name(event.get('name')) not in names:
            continue
        if any(event.get(k) and str(event[k])[:10] != item.get(field)
               for k, field in [('startDate','start'), ('endDate','end')]):
            return 'unknown'
        results.add(_offer(event))
    if not results and (not match or parser.events):
        return 'unknown'
    lines = [_line(v) for v in ' '.join(parser.parts).splitlines() if v.strip()]
    if 'paid' in results or _PAID.search(' '.join(lines)):
        return 'paid'
    if 'restricted' in results or (item.get('note') and
                                   re.search(r'бесплатн\w* (?:только|для (?!всех))', _line(item['note']))):
        return 'restricted'
    clear = False
    for i, line in enumerate(lines):
        for phrase in re.split(r'[.!。]\s+', line):
            if not _FREE.fullmatch(phrase):
                continue
            nearby = ' '.join(lines[max(0, i-1):i+2])
            if _RESTRICTED.search(nearby) or re.search(r'(?i)для детей|по субботам|opening night|vernissage', nearby):
                return 'restricted'
            clear = True
    if 'free' in results and any(_RESTRICTED.search(line) and _FREE.search(line) for line in lines):
        return 'restricted'
    if 'free' in results or (clear and match and len(parser.events) <= 1):
        return 'free'
    return 'unknown'


def _read(path):
    try:
        data = json.loads(path.read_text('utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _key(item):
    fields = ['admission-v1'] + [item.get(k) for k in ('url','title','title_orig','venue','start','end','note')]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _fresh(entry, today):
    try:
        age = (today - date.fromisoformat(entry['checked'])).days
        return 0 <= age < (1 if entry['status'] == 'unavailable' else 7)
    except (KeyError, ValueError, TypeError):
        return False


def _fetch(url):
    from museum_review import get_page
    return get_page(url, timeout=6, include_html=True)


def _check_host(group, fetch, today):
    rows = {}
    for url, items in group.items():
        try:
            page = fetch(url)
            for item in items:
                rows[_key(item)] = dict(status=classify(item, page), checked=today.isoformat())
        except Exception as exc:
            logger.debug("Не удалось проверить вход: %s", type(exc).__name__)
            for item in items:
                rows[_key(item)] = dict(status='unavailable', checked=today.isoformat())
    return rows


def prepare_admission(items, path, today, *, offline=False, fetch=None):
    """При офлайн-пересборке GitHub Pages получает только даты подтверждений."""
    folder = Path(path).parent
    local = folder / '.opa-cache' / 'admission.json'
    public = folder / 'afisha_admission.json'
    cache = {} if offline else _read(local)
    confirmed = _read(public)
    groups = defaultdict(lambda: defaultdict(list))
    candidates = {}
    for item in items:
        item.pop('_free_checked', None)
        if (item.get('free') is not None or manual_free(item) or not valid_url(item.get('url'))
                or item['end'] < today.isoformat()):
            continue
        key = _key(item)
        candidates[key] = item
        if not _fresh(cache.get(key), today) and key in confirmed:
            cache[key] = {'status':'free', 'checked':confirmed[key]}
        if not offline and not _fresh(cache.get(key), today):
            url = item['url']
            groups[urlsplit(url).hostname][url].append(item)
    if groups:
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [pool.submit(_check_host, group, fetch or _fetch, today) for group in groups.values()]
            for job in jobs:
                cache.update(job.result())
    verified = {}
    for key, item in candidates.items():
        entry = cache.get(key)
        if _fresh(entry, today) and entry['status'] == 'free':
            verified[key] = item['_free_checked'] = entry['checked']
    if not offline:
        local.parent.mkdir(exist_ok=True, parents=True)
        for file, payload in [(public, verified), (local, {k:cache[k] for k in candidates})]:
            if payload or file.exists():
                write_generated(file, json.dumps(payload, sort_keys=True, indent=2) + '\n')
    unavailable = sum(cache.get(k, {}).get("status") == "unavailable"
                      for k in candidates if isinstance(cache.get(k), dict))
    logger.info("Условия входа. Запросов: %d. Бесплатных выставок по данным музеев: %d. "
                "Без ответа: %d.", sum(map(len, groups.values())), len(verified), unavailable)
    return verified


__all__ = ['classify', 'manual_free', 'prepare_admission']
