"""Проверка публичных страниц, указанных в данных музеев, с возобновлением."""
import concurrent.futures
from datetime import datetime
import hashlib
from html.parser import HTMLParser
import ipaddress
import json
from pathlib import Path
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit, quote
from urllib.request import build_opener, HTTPRedirectHandler, Request

BASE = Path(__file__).resolve().parent
CACHE = BASE / '.opa-cache' / 'review'
AGENT = 'Mozilla/5.0 (compatible; OldPictureArt/1.0; +https://oldpictureart.ru/)'
LIMIT = 2_500_000


def load(file):
    return json.loads((BASE / file).read_text('utf-8-sig'))


def public_url(url):
    p = urlsplit(url)
    if (p.scheme not in ('http', 'https') or not p.hostname or p.username is not None
            or p.port not in (None, 80, 443) or '.' not in p.hostname):
        raise ValueError('Непубличный URL')
    host = p.hostname.encode('idna').decode('ascii')
    if not all(ipaddress.ip_address(a[4][0]).is_global
               for a in socket.getaddrinfo(host, p.port or 443, type=socket.SOCK_STREAM)):
        raise ValueError('Непубличный адрес')
    return urlunsplit((p.scheme, host + (f':{p.port}' if p.port else ''),
                       quote(p.path, safe="/%:@,;=+~!$&'()*-._"),
                       quote(p.query, safe="&=%@:,;+!?/*$'()~-._"), ''))


class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, public_url(newurl))


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.title = False
        self.heading = []
        self.base = ''
        self.words = []
        self.link = ''
        self.label = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ('style', 'script', 'svg', 'noscript'):
            self.skip += 1
        if tag in ('title', 'h1'):
            self.title = True
        if tag == 'base' and not self.base:
            self.base = (dict(attrs).get('href') or '').strip()
        if tag == 'a':
            self.link = (dict(attrs).get('href') or '').strip()
            self.label = []

    def handle_endtag(self, tag):
        if tag in ('style', 'script', 'svg', 'noscript'):
            self.skip = max(0, self.skip - 1)
        if tag in ('title', 'h1'):
            self.title = False
        if tag == 'a' and self.link:
            label = ' '.join(self.label)
            if label and not self.link.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
                self.links.append((label[:200], self.link))
            self.link = ''

    def handle_data(self, data):
        if not self.skip and data.strip():
            part = ' '.join(data.split())
            self.words.append(part)
            if self.title:
                self.heading.append(part)
            if self.link:
                self.label.append(part)


def get_page(url, timeout=9, *, include_html=False):
    result = dict(url=url, status='не проверено', final='', title='', text='', links=[],
                  when=datetime.now().astimezone().isoformat(timespec='seconds'))
    try:
        req = Request(public_url(url), headers={'User-Agent': AGENT, 'Accept': 'text/html,*/*;q=0.5'})
        with build_opener(PublicRedirects()).open(req, timeout=timeout) as stream:
            result['final'] = stream.geturl()
            if stream.headers.get_content_type() not in ('text/html', 'application/xhtml+xml', 'text/plain'):
                result['status'] = 'документ'
                return result
            data = stream.read(LIMIT)
            charset = stream.headers.get_content_charset()
            if not charset:
                match = re.search(br'charset\s*=\s*["\x27]?([-\w]+)', data[:6000], re.I)
                charset = match[1].decode('ascii') if match else 'utf-8'
        page = Page()
        page.feed(data.decode(charset, 'replace'))
        result['title'] = ' '.join(page.heading)[:250]
        result['text'] = ' '.join(page.words)[:120000]
        result['links'] = page.links[:1500]
        if page.base:
            result['base'] = urljoin(result['final'], page.base)
        if re.search(r'just a moment|captcha|проверка браузера|access denied|удостовериться|не робот|вы человек|запрос заблокирован|verify you are human', result['title'], re.I):
            result['status'] = 'защита сайта'
        elif len(result['text']) < 100:
            result['status'] = 'нет текста'
        elif re.search(r'page not found|страница не найдена|ошибка 404|\b404\b', result['title'], re.I):
            result['status'] = 'возможная 404'
        elif domain(result['final']) != domain(url):
            result['status'] = 'другой домен'
        else:
            result['status'] = 'доступна'
            if include_html:
                result['html'] = data.decode(charset, 'replace')
    except HTTPError as exc:
        result['status'] = 'HTTP ' + str(exc.code)
    except URLError as exc:
        result['status'] = type(exc.reason).__name__
    except Exception as exc:
        result['status'] = type(exc).__name__
    return result


def domain(url):
    host = (urlsplit(url).hostname or '').lower().removeprefix('www.')
    return host.encode('idna').decode('ascii')


def urls_for(record):
    for field in ('url', 'site', 'website', 'museum_site', 'address_source', 'source'):
        url = record.get(field)
        if isinstance(url, str) and url.startswith(('https://', 'http://')):
            yield url.strip()
    for url in record.get('fallback_urls') or []:
        if isinstance(url, str) and url.startswith(('https://', 'http://')):
            yield url.strip()


def directory():
    from sitebuild.places import museum_names, museum_info, museum_directory
    places = museum_directory()
    return [museum_info(n, places) for n in museum_names(load('posts_meta.json'), load('visits_meta.json'))]


def catalog():
    af = load('afisha.json')
    from sitebuild.venues import details_for
    cache = load('afisha_places.json')
    for item in af['sources'] + af['exhibitions']:
        info = details_for(item, cache)
        if not item.get('address') and info.get('address'):
            item['address'] = info['address']
        if not (item.get('site') or item.get('website')) and info.get('site'):
            item['site'] = info['site']
    return [('источник', item) for item in af['sources']] + [
        ('выставка', item) for item in af['exhibitions']] + [('собрание', item) for item in directory()]


def key(url):
    return hashlib.sha256(url.encode()).hexdigest() + '.json'


def download(urls, cache, workers=8, fetch=get_page):
    cache.mkdir(parents=True, exist_ok=True)
    by_host = {}
    for url in dict.fromkeys(urls):
        if not (cache / key(url)).is_file():
            by_host.setdefault(domain(url), []).append(url)
    print(f'Новых запросов {sum(map(len, by_host.values()))}, доменов {len(by_host)}', flush=True)
    def visit(group):
        for i, url in enumerate(group):
            if i:
                time.sleep(1.0)
            row = fetch(url)
            target = cache / key(url)
            tmp = target.with_suffix('.tmp')
            tmp.write_text(json.dumps(row, ensure_ascii=False), 'utf8')
            tmp.replace(target)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(visit, sorted(by_host.values(), key=len, reverse=True)))


def page_for(cache, url):
    path = cache / key(url)
    return json.loads(path.read_text('utf8')) if path.exists() else {}

PROGRAM = re.compile(r'выставк|афиш|экспозиц|exhibiti|what.s on|exposition|ausstellung|mostre|izlo.b|exposi|tentoonstelling|special exhibits', re.I)
VISIT = re.compile(r'контакты|как добраться|адреса|как нас найти|how to get|directions|contact|plan your visit|hours (?:and|&) location|anfahrt|kontakt|accès|come arrivare|indirizzo|accesso', re.I)


def related(row, pattern, limit):
    """Только явные ссылки с видимым названием в пределах того же сайта."""
    url = row.get('final')
    if not url or row['status'] != 'доступна':
        return []
    found = {}
    for label, href in row.get('links', []):
        if not pattern.search(label) or len(label) > 85 or re.search('виртуальн|политика|newsletter', label, re.I):
            continue
        try:
            target = urljoin(row.get('base') or url, href.strip()).split('#')[0]
            if (target.startswith(('http://', 'https://')) and domain(target) == domain(url)
                    and target.rstrip('/') != url.rstrip('/') and not re.search(
                        r'\.(?:pdf|zip|jpe?g|png|docx?)$|logout|signout|unsubscribe', target, re.I)):
                found[target] = len(label)
        except ValueError:
            continue
    return sorted(found, key=found.get)[:limit]


def more_urls(rows, cache):
    for kind, record in rows:
        first = record.get('url') or record.get('site') or record.get('website')
        if not first:
            continue
        if kind in ('источник', 'собрание'):
            page = page_for(cache, first.strip())
            yield from related(page, PROGRAM, 3 if kind == 'источник' else 1)
            site = record.get('site') or record.get('website') or first
            if record.get('address') and not any(
                    address_match(record['address'], page_for(cache, u).get('text', ''), record.get('city', ''))
                    for u in urls_for(record)):
                yield from related(page_for(cache, site), VISIT, 2)


MONTHS = (
    'январ january jan janvier januar gennaio enero januari stycznia',
    'феврал february feb février fevrier februar febbraio febrero februari lutego',
    'марта март march mar mars märz maerz marzo maart marca',
    'апрел april apr avril aprile abril kwietnia',
    'мая май may mai maggio mayo mei maja',
    'июня июнь june jun juin juni giugno junio czerwca',
    'июля июль july jul juillet juli luglio julio lipca',
    'август august aug août aout agosto augustus sierpnia',
    'сентябр сеп september sep sept septembre settembre septiembre września',
    'октябр october oct octobre oktober ottobre octubre października',
    'ноябр ноя november nov novembre noviembre listopada',
    'декабр дек december dec décembre dezember dicembre diciembre grudnia',
)


def date_match(text, value):
    """Ищем дату, отдельно помечаем совпадение без указанного года."""
    year, m, d = map(int, value.split('-'))
    month = '|'.join(w + (r'[ьяа]?' if re.match('[а-я]', w) else '') for w in MONTHS[m-1].split())
    day = rf'0?{d}(?:st|nd|rd|th|er)?'
    natural = rf'(?:{day}\.?\s+(?:de\s+)?(?:{month})|(?:{month})\.?\s+{day})'
    exact = (rf'(?<!\d)(?:{year}[-./年]0?{m}[-./月]0?{d}|0?{d}[-./]0?{m}[-./](?:{year}|{year%100})'
             rf'|{natural}\.?,?\s+(?:de\s+)?{year})(?!\d)')
    for pattern, kind in [(exact, 'дата с годом'),
                          (rf'(?<!\d)(?:{natural}(?!\.?,?\s+(?:de\s+)?\d{{4}})|0?{m}月0?{d}日)(?![\w])', 'день и месяц')]:
        found = re.search(pattern, text, re.I)
        if found:
            return kind, found.group()
    return 'нужна сверка', ''


def normalize(value):
    import unicodedata
    plain = unicodedata.normalize('NFKD', value.casefold().replace('ё', 'е'))
    return ' '.join(re.findall(r'[^\W_]+', ''.join(ch for ch in plain if not unicodedata.combining(ch))))


def address_match(address, text, city=''):
    """Номер дома и отличительная часть улицы должны быть рядом на одной странице."""
    stop = set(normalize(city).split()) | set(
        'ул улица проспект переулок наб набережная район город дом корпус строение область '
        'россия rue street avenue road square place via strasse platz calle boulevard plaza'.split())
    addr = normalize(address.split('(')[0]).split()
    words = [w for w in addr if len(w) >= 4 and w not in stop and w.isalpha()]
    numbers = [n for n in addr if re.fullmatch(r'\d{1,4}[а-яa-z]?', n)]
    if not words or not numbers:
        return False
    value = ' ' + normalize(text) + ' '
    for match in re.finditer(r'\b' + re.escape(numbers[0]) + r'\b', value):
        around = value[max(0, match.start()-65):match.end()+65]
        if any(' ' + w + ' ' in around for w in words):
            return True
    return False


def spreadsheet(path, fields, rows):
    import csv
    def safe(value):
        s = str(value or '')
        return "'" + s if s.lstrip().startswith(('=', '+', '-', '@')) else s
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, delimiter=';')
        writer.writerow(fields)
        for row in rows:
            writer.writerow([safe(s) for s in row])


def reports(rows, cache, out):
    out.mkdir(exist_ok=True, parents=True)
    links, institutions, events = {}, [], []
    def read(url):
        if not url:
            return {}
        page = page_for(cache, url)
        if url not in links:
            links[url] = {k: page.get(k, '') for k in ('status', 'final', 'title', 'when')}
            if not links[url]['status']:
                links[url]['status'] = 'не проверено'
        return page

    for kind, item in rows:
        direct = list(dict.fromkeys(urls_for(item)))
        primary = item.get('url') or item.get('site') or item.get('website') or ''
        page = read(primary)
        menu = list(more_urls([(kind, item)], cache))
        pages = {u: read(u) for u in dict.fromkeys(direct + menu)}
        address = item.get('address', '')
        proof = ''
        if address:
            for u in dict.fromkeys([item.get('address_source')] + direct + menu):
                if u in pages and pages[u].get('status') == 'доступна' and address_match(
                        address, pages[u].get('text', ''), item.get('city', '')):
                    proof = u
                    break
        label = ('совпали часть улицы и номер' if proof else 'нужна сверка') if address else (
            'виртуальный музей' if item.get('virtual') else 'адрес не подтверждён')
        status = page.get('status') or 'не проверено'
        if kind == 'выставка':
            text = page.get('text', '') if status == 'доступна' else ''
            start = date_match(text, item['start'])
            end = date_match(text, item['end'])
            events.append([item['title'], item['venue'], item['city'], item['start'], item['end'],
                           primary, status, *start, *end, address, label, proof, page.get('title')])
        else:
            candidates = [u for u in [primary] + menu if u and pages.get(u, {}).get('status') == 'доступна'
                          and PROGRAM.search(pages[u]['title'])]
            institutions.append([kind, item.get('museum') or item.get('name'), item.get('city'),
                                 item.get('site') or item.get('website'), primary, status,
                                 candidates[0] if candidates else '', address, item.get('address_source'),
                                 label, proof, page.get('title')])
    spreadsheet(out / 'links.csv', ['URL', 'Результат', 'После перехода', 'Заголовок', 'Время'],
                [[url, *meta.values()] for url, meta in sorted(links.items())])
    spreadsheet(out / 'museums.csv', ['Раздел', 'Музей', 'Город', 'Сайт', 'Основная ссылка', 'Результат',
                'Возможная программа по заголовку', 'Адрес', 'Заявленный источник адреса',
                'Автосверка адреса', 'Найденное совпадение', 'Заголовок'], institutions)
    spreadsheet(out / 'exhibitions.csv', ['Выставка', 'Место', 'Город', 'Начало', 'Окончание',
                'URL', 'Результат', 'Начало в тексте', 'Фрагмент', 'Окончание в тексте',
                'Фрагмент', 'Адрес', 'Автосверка адреса', 'Найденное совпадение', 'Заголовок'], events)
    print(f'Строк музеев {len(institutions)}, выставок {len(events)}, ссылок {len(links)}. Отчёты в {out}')
    print('Совпадения в тексте требуют проверки названия, филиала и возможного продления.')


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true', help='только собранные за сегодня ответы')
    parser.add_argument('--retry', action='store_true', help='повторить недоступные адреса один раз')
    args = parser.parse_args()
    cache = CACHE / datetime.now().date().isoformat()
    rows = catalog()
    direct = list(dict.fromkeys(u for _, r in rows for u in urls_for(r)))
    try:
        if not args.offline:
            download(direct, cache)
            if args.retry:
                retry = [u for u in direct if page_for(cache, u).get('status') not in
                         ('доступна', 'документ', 'защита сайта', 'HTTP 403', 'HTTP 429')]
                download(retry, cache / 'retry', fetch=lambda u: get_page(u, timeout=14))
                for u in retry:
                    if page_for(cache / 'retry', u).get('status') == 'доступна':
                        (cache / 'retry' / key(u)).replace(cache / key(u))
            download(more_urls(rows, cache), cache)
    finally:
        reports(rows, cache, cache / 'reports')


if __name__ == '__main__':
    main()
