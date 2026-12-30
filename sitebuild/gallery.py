"""Подписи, тематические подборки и разметка главной страницы."""

from functools import lru_cache
import hashlib
import re
from html import escape
from pathlib import Path

from site_common import split_title_date
from .html import russian_title, short_artist
from .media_variants import variant
from .topics import TOPICS, topics_for

# Первые две строки «Выбора редакции», затем идут свежие публикации.
_SELECTION = ("661", "332", "656", "397", "651", "649")
_FEATURES = ("138", "499", "206", "501", "528")
_NAMES = {
    "138": "Архип Куинджи", "206": "Илья Репин", "501": "Шарль Ангран",
    "528": "Илья Репин", "651": "Клод Моне", "656": "Уильям Орпен",
}
_TITLES = {"397": "Яблоки и виноград", "206": "Летний пейзаж"}
_PATHS = {
    "heart": "M12 21C10 19 2 14 2 8a5.4 5.4 0 0 1 10-2 5.4 5.4 0 0 1 10 2c0 6-8 11-10 13Z",
    "grid": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "list": "M3 5h1M9 5h12M3 12h1M9 12h12M3 19h1M9 19h12",
    "random": "M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-1 4-3m4-6c1-2 2-3 4-3h3m-3-3 3 3-3 3",
    "right": "M3 12h18m-7-7 7 7-7 7",
    "left": "M21 12H3m7-7-7 7 7 7",
    "open": "M5 19 19 5M6 5h13v13",
    "expand": "M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6",
    "sort": "M8 3v18l-4-4M16 21V3l4 4",
    "menu": "M3 6h18M3 12h18M3 18h18",
    "close": "M5 5l14 14M19 5 5 19",
}


def asset(name):
    """За одну сборку один файл встречается на сотнях страниц."""
    path = Path(__file__).resolve().parents[1] / "docs" / name
    stat = path.stat()
    return _version(name, path, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=64)
def _version(name, path, modified, size):
    data = path.read_bytes()
    data = data.replace(b"\r\n", b"\n")
    return f"{name}?v={hashlib.sha256(data).hexdigest()[:10]}"


def icon(key):
    return (f'<svg class="home-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="{_PATHS[key]}"/></svg>')


def like_button(pid=""):
    return (f'<button type="button" class="gallery-like" data-like="{escape(str(pid))}" '
            f'aria-label="В избранное" aria-pressed="false">{icon("heart")}</button>')


def card_data(post):
    pid = str(post.get("id", ""))
    title, date = split_title_date(post.get("title", ""))
    if not re.search("[А-Яа-яЁё]", title.split("(", 1)[0]):
        title = russian_title(title) or title
    title = _TITLES.get(pid, title)
    date = re.sub(r"(?<=\d)-(?=\d)", "–", date) or str(post.get("creation_year") or "")
    artist = _NAMES.get(pid) or short_artist(post.get("artist", ""))
    topics = topics_for(post)
    attrs = {
        "topics": " ".join(topics),
        "medium": (post.get("medium") or "").replace(" x ", " × "),
        "image": (post.get("images") or [""])[0],
        "work-date": date,
    }
    if post.get("thumbs"):
        for fmt in ("webp", "avif"):
            attrs[fmt] = variant(post["thumbs"][0], "." + fmt)
    if pid in _SELECTION:
        attrs["pick"] = _SELECTION.index(pid) + 1
    if pid in _FEATURES:
        attrs["feature"] = _FEATURES.index(pid) + 1
    data = " ".join(f'data-{k}="{escape(str(v))}"' for k, v in attrs.items() if v)
    return data, title, artist


def card_template():
    """Общая разметка для всех картин. Данные вставляются через textContent."""
    return f"""<template id="card-template">
      <a class="card-img"><img loading="lazy" decoding="async" alt=""></a>
      <div class="card-body">
        <div class="card-artist"><a class="card-link"></a></div>
        <div class="card-title"><a class="opa-card-title-link"></a></div>
        <a class="tile-link"><span class="tile-title"></span><span class="tile-credit"><span></span></span></a>
        {like_button()}
        <div class="card-museum"></div>
        <div class="card-date"></div>
      </div>
      <div class="card-facts"></div>
    </template>"""


def topics():
    entries = [("", "Все")] + list(TOPICS.items())
    return "".join(f'<button type="button" data-topic="{key}" '
                   f'aria-pressed="{str(not key).lower()}">{label}</button>' for key, label in entries)


def pager(label):
    return f"""<div class="page-arrows" role="group" aria-label="{label}">
      <span class="page-position" aria-live="polite"></span>
      <button type="button" class="circle" data-step="-1" aria-label="Назад">{icon('left')}</button>
      <button type="button" class="circle" data-step="1" aria-label="Дальше">{icon('right')}</button>
    </div>"""


def feature():
    return f"""<section class="daily" aria-label="Картина дня" hidden>
      <div class="daily-info">
        <p class="daily-kicker">Картина дня</p>
        <div aria-live="polite" aria-atomic="true">
          <h2 class="daily-title"></h2>
          <p class="daily-artist"></p>
        </div>
        <p class="daily-details"><span></span><a></a></p>
        <div class="daily-actions">
          <a class="daily-link">Рассмотреть {icon('open')}</a>{like_button()}
        </div>
      </div>
      <figure>
        <a class="daily-image"><img alt="" fetchpriority="high" decoding="async">
          <span class="daily-expand">{icon('expand')}</span>
        </a>
      </figure>
    </section>"""


__all__ = ["asset", "card_data", "card_template", "feature", "icon", "like_button", "pager", "topics"]
