# -*- coding: utf-8 -*-
"""Пути, размеры картинок, канал и доступ к Telegram (.env).

Часть сборки сайта (build_site.py), вынесена в отдельный модуль.
"""

import json
import os


def load_dotenv(path=".env"):
    if not os.path.exists(path): return
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))

load_dotenv()

API_ID = os.environ.get("API_ID")
API_HASH = os.environ.get("API_HASH")
PHONE = os.environ.get("PHONE")

CHANNEL_URL = "https://t.me/oldpictureart"
OUTPUT_DIR = "docs"
IMAGES_DIR = "docs/images"
META_FILE = "posts_meta.json"
PROCESSED_FILE = "processed_ids.json"
DICTIONARY_FILE = "medium_dictionary.json"

MAX_IMAGE_SIZE_MB = 100
MAX_IMAGE_DIMENSION = 4096
JPEG_QUALITY = 95
THUMB_DIR = "docs/images/thumbs"
# Миниатюры показываются шириной до 290px (плитки посещений), чаще около
# 130px. 600px хватает на экран с двойной плотностью; 1200px при качестве 90
# весили по 150–450 КБ, и первый экран главной тянул больше 3 МБ.
THUMB_DIMENSION = 600
THUMB_QUALITY = 85

# Копия для просмотра в лупе. Оригиналы бывают по пять тысяч пикселей и
# по нескольку мегабайт: на мобильном интернете такая картинка едет полминуты,
# а разглядеть на телефоне больше двух тысяч всё равно нельзя. Кнопка
# «Скачать картину» по-прежнему отдаёт оригинал как есть.
VIEW_DIR = "docs/images/views"
VIEW_DIMENSION = 2000
VIEW_QUALITY = 82


def load_telegram_proxies(path="telegram_proxies.secret"):
    """Локальный JSON-массив прокси нужен только при чтении канала."""
    try:
        with open(path, encoding="utf-8-sig") as stream:
            proxies = json.load(stream)
    except FileNotFoundError:
        return []
    except ValueError:
        raise ValueError(f"{path}: не удалось прочитать список прокси") from None
    if not isinstance(proxies, list) or not all(
        isinstance(entry, dict)
        and isinstance(entry.get("server"), str) and entry["server"].strip()
        and isinstance(entry.get("secret"), str) and entry["secret"].strip()
        and type(entry.get("port")) is int and 0 < entry["port"] < 65536
        for entry in proxies
    ):
        raise ValueError(f"{path}: нужен список прокси с полями server, port и secret")
    return proxies

# ---------------------------------------------------------- карточка ссылки
#
# Когда ссылку на картину кидают в мессенджер, превью берёт og:image. Раньше
# это была сама картина — красиво, но безымянно: кто автор и что это, видно
# только если открыть. Карточка добавляет к картине подпись, набранную теми же
# цветами, что и сайт.
CARD_DIR = "docs/images/cards"


SIZES_FILE = "image_sizes.json"

__all__ = [
    'load_dotenv',
    'API_ID',
    'API_HASH',
    'PHONE',
    'CHANNEL_URL',
    'OUTPUT_DIR',
    'IMAGES_DIR',
    'META_FILE',
    'PROCESSED_FILE',
    'DICTIONARY_FILE',
    'MAX_IMAGE_SIZE_MB',
    'MAX_IMAGE_DIMENSION',
    'JPEG_QUALITY',
    'THUMB_DIR',
    'THUMB_DIMENSION',
    'THUMB_QUALITY',
    'VIEW_DIR',
    'VIEW_DIMENSION',
    'VIEW_QUALITY',
    'load_telegram_proxies',
    'CARD_DIR',
    'SIZES_FILE',
]
