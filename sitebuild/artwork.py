"""Разметка страницы картины. Вычисления с изображениями выполняются при сборке."""

from html import escape as h
import math
from pathlib import Path
import re

from site_common import split_title_date
from .config import OUTPUT_DIR
from .html import russian_title
from .images import Image, PIL_AVAILABLE, image_size
from .topics import TOPICS, local_image, topics_for


def names(post):
    title, date = split_title_date(post.get("title", ""))
    translation = russian_title(title)
    original = ""
    if translation and not re.search("[А-Яа-яЁё]", title.split("(", 1)[0]):
        original = title.replace("(" + translation + ")", "", 1).strip()
        title = translation
    date = re.sub(r"(?<=\d)-(?=\d)", "–", date) or str(post.get("creation_year") or "")
    return title, original, date


def heading(post, artist_link):
    title, original, date = names(post)
    if re.fullmatch(r"\d{4}", date):
        date += " год"
    year = f'<p class="eyebrow">{h(date)}</p>' if date else ""
    native = f'<p class="work-original">{h(original)}</p>' if original else ""
    compact = " work-long" if len(title) > 80 else (" work-medium" if len(title) > 34 else "")
    return (f'<header class="post-head{compact}">{year}<h1>{h(title)}</h1>{native}'
            f'<p class="work-artist">{artist_link}</p></header>')


def topic_links(post):
    links = "".join(f'<a href="index.html#topic-{key}">{h(TOPICS[key])}</a>' for key in topics_for(post))
    return f'<nav class="work-topics" aria-label="Темы картины">{links}</nav>' if links else ""


def responsive_image(post, index):
    """Только копии той же репродукции. Оригинал высокого разрешения остаётся у лупы."""
    src = post["images"][index]
    size = image_size(src)
    if not size:
        return ""
    w, height = size
    candidates = {w: src}
    for key in ("thumbs", "views"):
        files = post.get(key) or []
        if index >= len(files) or not files[index]:
            continue
        path = files[index]
        dims = image_size(path)
        # Защита от кадрированных миниатюр и смещения индекса в альбоме.
        if dims and abs(dims[0] * height / (dims[1] * w) - 1) < .02:
            candidates.setdefault(dims[0], path)
    if len(candidates) < 2:
        return ""
    sources = ", ".join(f"{h(path)} {width}w" for width, path in sorted(candidates.items()))
    return (f' srcset="{sources}" sizes="(max-width: 760px) calc(100vw - 24px), '
            '(max-width: 990px) calc(100vw - 360px), (max-width: 1280px) 62vw, 780px"')


def palette(post):
    """Пять основных оттенков первой работы, в том числе при просмотре через file://."""
    if not PIL_AVAILABLE:
        return ""
    try:
        path = local_image(post, Path(OUTPUT_DIR))
        if not path:
            return ""
        with Image.open(path) as src:
            src.thumbnail((192, 192))
            reduced = src.convert("RGB").quantize(colors=48, method=Image.Quantize.FASTOCTREE)
            rgb = reduced.getpalette()
            pixels = {bytes(rgb[i*3:i*3+3]): n for n, i in reduced.getcolors()}
            # Частые цвета с поправкой на насыщенность и отличие от уже выбранных.
            chosen = []

            def weight(color):
                contrast = min((math.dist(color, c)**2 for c in chosen), default=1)
                return math.sqrt(pixels[color]) * (1 + (max(color) - min(color)) / 70) * contrast

            for _ in range(min(5, len(pixels))):
                color = max(pixels, key=weight)
                chosen.append(color)
                del pixels[color]
            colors = ["#" + color.hex() for color in chosen]
    except (OSError, ValueError):
        return ""
    buttons = "".join(
        f'<button type="button" class="palette-swatch" data-color="{color}" style="background:{color}" '
        f'title="{color} — скопировать" aria-label="Скопировать цвет {color}"></button>'
        for color in colors)
    return (f'<div class="color-palette" id="color-palette"><span>Палитра</span>{buttons}'
            '<output aria-live="polite"></output></div>')


def dimensions(value):
    """Размер каталога записан в порядке высота × ширина. Учитываем только известные единицы."""
    number = r"(\d{1,5}(?:[.,]\d{1,3})?)"
    match = re.fullmatch(rf"\s*{number}\s*[xх×]\s*{number}\s*(см|мм|м|cm|mm|m)\s*", value or "", re.I)
    if not match:
        return None
    factor = {"мм": .1, "mm": .1, "м": 100, "m": 100}.get(match[3].lower(), 1)
    dims = tuple(round(float(val.replace(",", ".")) * factor, 3) for val in match.groups()[:2])
    return dims if min(dims) > 0 else None


def scale_panel(post):
    dims = dimensions(post.get("size"))
    files = post.get("thumbs") or post.get("images")
    if not dims or not files:
        return ""
    height, width = dims
    # Координаты в сантиметрах. Полотно и человек масштабируются вместе.
    frame_y = max(0, 145 - height / 2)
    top = max(170, height + frame_y) + 10
    size = f"{height:g} × {width:g} см".replace(".", ",")
    return f"""<div class="work-scale" data-width="{width:g}" data-height="{height:g}">
      <svg viewBox="0 0 {width+110:g} {top+6:g}" role="img" aria-label="Картина {size} рядом с человеком ростом 170 см">
        <g transform="translate(0 {top:g})">
          <path class="scale-floor" d="M0 0H{width+110:g}"/>
          <image href="{h(files[0])}" x="94" y="{-frame_y-height:g}" width="{width:g}" height="{height:g}" preserveAspectRatio="none"/>
          <rect x="94" y="{-frame_y-height:g}" width="{width:g}" height="{height:g}" fill="none" stroke="currentColor" stroke-width=".6"/>
          <g class="scale-human" transform="translate(43 0)">
            <ellipse cy="-159" rx="8.2" ry="11"/>
            <path d="M-5-151L-5-144Q-9-143-17-140Q-22-138-22-126L-26-84Q-26-77-22-76L-19-83L-15-111L-13-119L-15-90L-13-42L-12-7L-16-2L-15 0H-5L-4-7L-3-39L0-77L3-39L4-7L5 0H15L16-2L12-7L13-42L15-90L13-119L15-111L19-83L22-76Q26-77 26-84L22-126Q22-138 17-140Q9-143 5-144L5-151Z"/>
          </g>
        </g>
      </svg>
      <div class="scale-controls">
        <span>Размер картины</span><strong>{size}</strong>
        <label for="work-height">Рост человека <output for="work-height">170 см</output></label>
        <input id="work-height" type="range" min="120" max="210" value="170" step="1" aria-valuetext="170 см">
        <small>Размеры без рамы. Высота размещения условная.</small>
      </div>
    </div>"""


def tabs(group, label, entries):
    """Без JS все разделы видны. Скрипт переводит ссылки в переключатели."""
    entries = [(key, name, content) for key, name, content in entries if content]
    if not entries:
        return ""
    links = "".join(f'<a href="#{group}-{key}">{h(name)}</a>' for key, name, _ in entries)
    panels = "".join(f'<div class="work-panel" id="{group}-{key}">{content}</div>'
                     for key, _, content in entries)
    return (f'<section class="work-tabs" aria-label="{h(label)}">'
            f'<nav class="work-tablist" aria-label="{h(label)}">{links}</nav>{panels}</section>')


__all__ = ["names", "heading", "topic_links", "responsive_image", "palette", "dimensions", "scale_panel", "tabs"]
