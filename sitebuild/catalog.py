"""Общие проверки каталога для генератора и Git. Только стандартная библиотека."""
from datetime import date
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from site_common import latin_slug

REQUIRED = ("title", "venue", "city", "country", "start", "end", "url")
AREAS = (("moscow", "Москва"), ("spb", "Петербург"), ("regions", "Другие города"))
EPOCHS = (("old", "Старые мастера"), ("xix", "XIX век"), ("impr", "Импрессионизм"),
          ("russian", "Русское искусство"), ("modern", "Модерн и авангард"), ("east", "Искусство Востока"))


def _iso(s):
    try:
        return date.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def valid_url(url):
    """Ссылки на внешние страницы выставок, музеев и источников."""
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
        return False
    try:
        parts = urlsplit(url)
        return bool(parts.scheme in ('https', 'http') and parts.hostname
                    and parts.username is None and '\\' not in parts.netloc
                    and parts.port != 0)
    except ValueError:
        return False


def problems(item):
    """Что не так с записью афиши — пустой список, если всё хорошо."""
    out = []
    if not isinstance(item, dict):
        return ["это не запись (нужны фигурные скобки)"]
    for k in REQUIRED:
        if not isinstance(item.get(k), str) or not item[k].strip():
            out.append(f"нет поля {k}")
    start, end = _iso(item.get("start")), _iso(item.get("end"))
    if item.get("start") and not start:
        out.append(f"start не дата ГГГГ-ММ-ДД: {item.get('start')}")
    if item.get("end") and not end:
        out.append(f"end не дата ГГГГ-ММ-ДД: {item.get('end')}")
    if start and end and end < start:
        out.append("end раньше start")
    if item.get("url") and not valid_url(item["url"]):
        out.append("url должен быть полным адресом http:// или https://")
    if ("lat" in item) != ("lon" in item):
        out.append("lat и lon пишутся парой")
    elif "lat" in item:
        try:
            lat, lon = float(item["lat"]), float(item["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except (TypeError, ValueError):
            out.append("lat и lon — числа: широта от -90 до 90, долгота от -180 до 180")
    if item.get("area") and item["area"] not in dict(AREAS):
        out.append(f"area бывает только {', '.join(k for k, _ in AREAS)}")
    tags = item.get("tags")
    if tags is not None and (not isinstance(tags, list) or
                             any(not isinstance(t, str) or t not in dict(EPOCHS) for t in tags)):
        out.append(f"tags — список из: {', '.join(k for k, _ in EPOCHS)}")
    for k in ("artists",):
        if item.get(k) is not None and not isinstance(item[k], list):
            out.append(f"{k} — список имён, как в постах: [\"Пьер Огюст Ренуар\"]")
    return out


def afisha_id(item):
    """Якорь записи на странице: латиница из названия и города."""
    return "a-" + (latin_slug(f"{item.get('title', '')} {item.get('city', '')}", 70) or "x")


def catalog_stamp(current, archive):
    """Проверяется содержимое, пробелы и окончания строк на него не влияют."""
    payload = json.dumps([current, archive], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return '<meta name="opa-catalog" content="' + hashlib.sha256(payload.encode()).hexdigest() + '">'


def stamp_for(path):
    main = Path(path)
    archive = main.with_name("afisha_archive.json")
    return catalog_stamp(json.loads(main.read_text(encoding="utf-8")),
                         json.loads(archive.read_text(encoding="utf-8")) if archive.exists() else None)


__all__ = ["AREAS", "REQUIRED", "EPOCHS", "afisha_id", "valid_url", "problems", "catalog_stamp", "stamp_for"]
