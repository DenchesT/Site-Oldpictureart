"""Привязка афиши к собраниям. Не меняет afisha.json и не требует новых полей."""
from collections import defaultdict
from datetime import date
import hashlib
import json
import logging
from pathlib import Path
import re
from urllib.parse import urlsplit

from .catalog import valid_url
from .safety import atomic_json

CACHE = Path(".opa-cache/exhibition-matches.json")
REPORT = Path(".opa-cache/exhibition-report.json")
logger = logging.getLogger("build_site")

# Устойчивые названия, которые не получить перестановкой слов или инициалами.
ALIASES = {
    "Государственная Третьяковская галерея, Москва": ("ГТГ", "Третьяковка", "Tretyakov Gallery"),
    "ГМИИ им. А.С. Пушкина, Москва": ("ГМИИ", "Пушкинский музей", "Музей Пушкина", "Pushkin Museum"),
    "Государственный Эрмитаж": ("Эрмитаж", "Hermitage", "State Hermitage Museum"),
    "Государственный Русский музей, Санкт-Петербург": ("Русский музей", "ГРМ", "Russian Museum"),
    "ГИМ, Москва": ("Государственный исторический музей", "Исторический музей"),
    "Музей д’Орсе, Париж": ("Орсе", "Музей Орсе", "Musée d'Orsay", "Musee d'Orsay"),
    "Лувр, Париж (в запаснике)": ("Louvre", "Musée du Louvre"),
    "Национальный музей Прадо, Мадрид": ("Прадо", "Museo del Prado"),
    "Метрополитен-музей, Нью-Йорк": ("The Met", "Metropolitan Museum of Art"),
}
CITIES = {"спб": "санкт петербург", "петербург": "санкт петербург", "мск": "москва"}
ADDRESS_WORDS = {"ул": "улица", "просп": "проспект", "пер": "переулок", "наб": "набережная",
                 "пл": "площадь", "корп": "корпус", "стр": "строение", "им": "имени"}


def norm(value):
    text = str(value or "").casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", text))


def city(value):
    name = norm(value)
    return CITIES.get(name, name)


def label(value):
    name = re.sub(r"\bим\b", "имени", norm(value))
    return re.sub(r"\bгосударственн(?:ый|ая|ое|ые)\b\s*", "", name).strip()


def street(value, town, country):
    text = norm(re.sub(r"\([^)]*\)", "", value or ""))
    for part in (town, country):
        if part:
            text = re.sub(r"\b" + re.escape(part) + r"\b", " ", text)
    words = [ADDRESS_WORDS.get(w, w) for w in text.split() if w not in ("г", "д", "дом")]
    # Не путать два разных дома на одной улице или совпадающие города.
    if not any(w[0].isdigit() for w in words) or not any(len(w) > 2 and w.isalpha() for w in words):
        return ""
    return "".join(words).replace("улицаимени", "улица")


def host(url):
    if not valid_url(url):
        return ""
    return urlsplit(url).hostname.casefold().removeprefix("www.").rstrip(".")


def point(record):
    try:
        lat, lon = float(record["lat"]), float(record["lon"])
        if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat or lon):
            return lat, lon
    except (KeyError, ValueError, TypeError):
        pass
    return None


def identity(item):
    return "|".join((norm(item["country"]), city(item["city"]), label(item["venue"])))


def aliases(info, extra):
    name = info["name"]
    base = re.sub(r"\([^)]*\)", "", name).split(",")[0].strip()
    values = {name, base, *ALIASES.get(name, ()), *extra}
    words = norm(base).split()
    if 3 <= len(words) <= 7:
        values.add("".join(w[0] for w in words if len(w) > 1))
    return {label(x) for x in values if len(label(x)) > 1}


def compatible(a, b):
    return not a or not b or a == b


def match(item, candidates, memory):
    """Город ограничивает выбор. У разных корпусов нередко один домен."""
    from generate_map import distance_km
    town, country = city(item["city"]), norm(item["country"])
    venue = label(item["venue"])
    tail = label(item["venue"].rsplit(",", 1)[-1])
    addr = street(item.get("address"), town, country)
    domain = host(item.get("museum_site")) or host(item["url"])
    xy = None if item.get("approx") else point(item)
    saved = memory.get(identity(item), {})
    if not isinstance(saved, dict):
        saved = {}
    scores = []
    for m in candidates.get(town, []):
        if not compatible(m["country_key"], country):
            continue
        name = m["name"]
        direct = venue in m["labels"] or (tail in m["labels"] and len(tail) >= 6)
        explicit = name == (item.get("museum") or "").strip()
        address = bool(addr and addr == m["street"])
        site = bool(domain and domain == m["domain"])
        dist = distance_km({"lat": xy[0], "lon": xy[1]}, m) * 1000 if xy and not m.get("approx") and point(m) else None
        # При конфликте здания с головным музеем оставляем отдельную точку.
        if dist is not None and dist > 350 and not address:
            continue
        far = dist is not None and dist > 120
        conflict = bool(addr and m["street"] and not address)
        branch = "," in item["venue"] or re.search(r"\b(филиал|корпус|павильон|отделение)\b", venue)
        if direct and not (far and conflict):
            score = 100
        elif address:
            score = 85
        elif dist is not None and dist <= 35:
            score = 75
        elif explicit and not (branch and conflict and (far or (dist is not None and
                re.search(r"\b(корпус|галерея|павильон|филиал)\b", tail)))):
            score = 70
        elif (saved.get("museum") == name and not far and compatible(saved.get("address"), addr)
              and (addr and addr == saved.get("address") or compatible(saved.get("site"), domain))
              and (not conflict or addr == saved.get("address"))):
            score = 65
        elif conflict or far:
            continue
        elif site and not branch:
            score = 55
        else:
            continue
        scores.append((score + 5*address + 3*site + 2*explicit + int(dist is not None and dist <= 35), name))
    scores.sort(reverse=True)
    if len(scores) > 1 and scores[0][0] == scores[1][0]:
        return None, "несколько подходящих музеев"
    if not scores:
        return None, "нет надёжного совпадения"
    return scores[0][1], ""


def read_memory(path):
    if not path:
        return {}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def save_optional(path, data):
    try:
        atomic_json(path, data, backup=False)
    except (ValueError, OSError) as exc:
        logger.warning("Карта выставок: не удалось записать %s (%s)", path, exc)


def venue_id(key):
    return "venue-" + hashlib.sha256(key.encode()).hexdigest()[:20]


def resolve(items, museums, *, extra=None, memory=None):
    """Привязки по ID события, дополнительные места и причины пропусков."""
    from generate_map import distance_km
    candidates = defaultdict(list)
    for m in museums:
        if m.get("skip") or not m.get("city") or not point(m):
            continue
        town, country = city(m["city"]), norm(m.get("country"))
        candidates[town].append(dict(m, labels=aliases(m, (extra or {}).get(m["name"], ())),
            street=street(m.get("address"), town, country), country_key=country, domain=host(m.get("site"))))

    links, venues, missing = {}, {}, {}
    memory = memory if memory is not None else {}
    # Сначала записи с координатами, затем остальные выставки на тех же площадках.
    ordered = sorted(items, key=lambda it: (not point(it), bool(it.get("approx")), identity(it), it["id"]))
    learned = defaultdict(set)
    for it in ordered:
        ident = it["id"]
        key = identity(it)
        if it.get("virtual") or it.get("skip"):
            missing[ident] = "нет физической площадки"
            continue
        name, reason = match(it, candidates, memory)
        if name:
            links[ident] = name
            learned[key].add(name)
            continue
        if not point(it) or it.get("approx"):
            missing[ident] = "координаты только по городу" if it.get("approx") else reason + ", нет координат"
            continue
        # Площадка без картин: собственная точка, без фиктивной страницы музея.
        # При одинаковом адресе учитываем уточнения названия (например, название филиала).
        addr = street(it.get("address"), city(it["city"]), norm(it["country"]))
        vid = venue_id(key)
        coords = dict(zip(("lat", "lon"), point(it)))
        for other, v in venues.items():
            if (city(v["city"]) == city(it["city"]) and norm(v["country"]) == norm(it["country"])
                    and addr and addr == v["street"] and distance_km(v, coords) < .1
                    and label(v["name"].rsplit(",", 1)[-1]) == label(it["venue"].rsplit(",", 1)[-1])):
                vid = other
                break
        if vid in venues and (distance_km(venues[vid], coords) > .35 or
                              not compatible(venues[vid]["street"], addr)):
            vid = venue_id(key + "|" + (addr or str(point(it))))
        site = it.get("museum_site")
        venues.setdefault(vid, dict(name=it["venue"].strip(), city=it["city"].strip(),
            country=it["country"].strip(), lat=float(it["lat"]), lon=float(it["lon"]),
            address=it.get("address") or "", site=site if valid_url(site) else "", street=addr))
        links[ident] = vid

    # Повторные афиши без координат подхватывают точку из того же каталога.
    # Не переносим адрес на одноимённый филиал.
    siblings = defaultdict(set)
    entrances = defaultdict(set)
    for it in ordered:
        if it["id"] in links:
            target = links[it["id"]]
            siblings[identity(it)].add(target)
            # У нескольких залов может быть общий вход, адрес которого
            # отличается от основного адреса музея. Учитываем город и название.
            town, country = city(it["city"]), norm(it["country"])
            addr = street(it.get("address"), town, country)
            prefix = label(it["venue"].split(",")[0])
            if addr and point(it) and not it.get("approx") and prefix:
                entrances[town, country, prefix, addr].add(target)
    for it in ordered:
        if it["id"] not in missing or point(it) or it.get("virtual") or it.get("skip"):
            continue
        town, country = city(it["city"]), norm(it["country"])
        addr = street(it.get("address"), town, country)
        prefix = label(it["venue"].split(",")[0])
        matches = entrances.get((town, country, prefix, addr), set())
        if len(matches) == 1:
            target = next(iter(matches))
            links[it["id"]] = target
            del missing[it["id"]]
            if target not in venues:
                learned[identity(it)].add(target)
    for it in ordered:
        key = identity(it)
        names = learned.get(key)
        choices = siblings[key]
        if len(choices) > 1:
            memory.pop(key, None)
            continue
        if it["id"] in missing and choices and not (it.get("virtual") or it.get("skip") or point(it)):
            target = next(iter(choices))
            addr = street(it.get("address"), city(it["city"]), norm(it["country"]))
            if target in venues and compatible(addr, venues[target]["street"]):
                links[it["id"]] = target
                del missing[it["id"]]
        if names and len(names) == 1 and links.get(it["id"]) in names:
            memory[key] = {"museum": next(iter(names)), "site": host(it.get("museum_site")) or host(it["url"]),
                           "address": street(it.get("address"), city(it["city"]), norm(it["country"]))}
    return links, venues, missing


def prepare(items, known, *, offline=True, remember=False, today=None, path="afisha.json",
            places="afisha_places.json", folder=CACHE.parent):
    """Общий план для генераторов. Поиск новых точек запускается только при сборке карты."""
    from .afisha import locate
    from .places import museum_directory, museum_info
    from .venues import supplement
    from .text import load_json

    day = (today or date.today()).isoformat()
    directory = museum_directory()
    museums = [museum_info(n, directory) for n in sorted(known)]
    extra = defaultdict(list)
    for name, info in directory[0].items():
        if info.get("same_as"):
            extra[info["same_as"]].append(name)
        if info.get("query") and not re.search(r"\d", info["query"]):
            extra[name].append(info["query"])
    data = load_json(path, {})
    sources = data.get("sources", []) if isinstance(data, dict) else []
    rows = [dict(it) for it in items]
    # Независимые точки площадок: координаты головного музея не являются
    # доказательством того, что выставка проходит именно в его здании.
    points = locate(rows, (), True, places)
    supplement(rows, sources, points, places, offline=True)
    memory = read_memory(folder / CACHE.name)
    for it in rows:
        if it["id"] in points:
            it["lat"], it["lon"], it["approx"] = points[it["id"]]
        elif not it.get("query"):
            old = memory.get(identity(it))
            if isinstance(old, dict) and point(old) and compatible(old.get("address"), street(
                    it.get("address"), city(it["city"]), norm(it["country"]))):
                it["lat"], it["lon"] = point(old)

    links, venues, missing = resolve(rows, museums, extra=extra, memory=memory)
    pending = [it for it in rows if it["id"] in missing and it["end"] >= day
               and not (it.get("virtual") or it.get("skip") or it.get("approx"))]
    if pending and not offline:
        try:
            fresh = locate(pending, (), False, places)
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Поиск площадок временно недоступен: %s", exc)
        else:
            for it in pending:
                if it["id"] in fresh:
                    it["lat"], it["lon"], it["approx"] = fresh[it["id"]]
            links, venues, missing = resolve(rows, museums, extra=extra, memory=memory)

    venue_keys = defaultdict(set)
    for row in rows:
        if row["id"] in links:
            venue_keys[identity(row)].add(links[row["id"]])
    for original, row in zip(items, rows):
        target = links.get(row["id"])
        if target in venues:
            v = venues[target]
            original["_venue"] = target
            original["lat"], original["lon"] = v["lat"], v["lon"]
            original.pop("approx", None)
            original.pop("museum", None)
            if len(venue_keys[identity(row)]) == 1:
                memory[identity(row)] = {"lat": v["lat"], "lon": v["lon"], "address": v["street"]}
        elif target:
            original["museum"] = target

    if remember:
        save_optional(folder / CACHE.name, memory)
        report = {"дата": day, "в музеях": 0, "на новых площадках": 0, "без точной привязки": []}
        for it in rows:
            if it["end"] < day:
                continue
            target = links.get(it["id"])
            if target:
                report["на новых площадках" if target in venues else "в музеях"] += 1
            else:
                report["без точной привязки"].append({
                    **{k: it[k] for k in ("title", "venue", "city", "url")}, "причина": missing[it["id"]]})
        save_optional(folder / REPORT.name, report)
        logger.info("Карта выставок: в музеях %d, на дополнительных площадках %d, без точной привязки %d",
                 report["в музеях"], report["на новых площадках"], len(report["без точной привязки"]))
        for row in report["без точной привязки"]:
            logger.warning("Без точки: «%s» — %s, %s (%s)", row["title"], row["venue"], row["city"], row["причина"])
    return links, venues

__all__ = [
    "CACHE", "REPORT", "ALIASES", "CITIES", "ADDRESS_WORDS", "norm", "city",
    "label", "street", "host", "point", "identity", "aliases", "compatible",
    "match", "read_memory", "save_optional", "venue_id", "resolve", "prepare",
]
