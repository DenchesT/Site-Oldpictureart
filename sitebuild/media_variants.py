"""Производные файлы каталога, с исходным JPEG в качестве резерва."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
import tempfile

logger = logging.getLogger("build_site")
_ROOT = Path(__file__).resolve().parents[1] / "docs"


@lru_cache(maxsize=2048)
def _prefix(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()[:20]


def variant(src, suffix):
    path = _ROOT / src
    if not path.is_file() or not path.resolve().is_relative_to(_ROOT / 'images'):
        return ''
    relative = 'images/formats/' + _prefix(path) + suffix
    return relative if (_ROOT / relative).is_file() else ''


def _encode(pair):
    src, gallery = pair
    try:
        from PIL import Image, ImageOps
        path = _ROOT / src
        if not path.resolve().is_relative_to(_ROOT / 'images'):
            return
        base = _ROOT / 'images/formats' / _prefix(path)
        formats = [('.mini.webp', 'WEBP', 74)]
        if gallery:
            formats.extend([('.webp', 'WEBP', 84), ('.avif', 'AVIF', 68)])
        image = None
        for suffix, fmt, quality in formats:
            dest = base.with_suffix(suffix)
            if dest.is_file() and dest.stat().st_size:
                continue
            if image is None:
                with Image.open(path) as original:
                    image = ImageOps.exif_transpose(original).convert('RGB')
            copy = image.copy()
            size = 160 if suffix.startswith('.mini') else 600
            copy.thumbnail((size, size), Image.Resampling.LANCZOS)
            with tempfile.NamedTemporaryFile(dir=base.parent, delete=False) as tmp:
                name = tmp.name
            try:
                copy.save(name, format=fmt, quality=quality, speed=8, max_threads=1)
                os.replace(name, dest)
            finally:
                Path(name).unlink(missing_ok=True)
    except Exception as exc:
        logger.warning('Превью %s: %s', src, exc)


def prepare_variants(posts, visits):
    try:
        _prefix.cache_clear()
        (_ROOT / 'images/formats').mkdir(exist_ok=True, parents=True)
        files = {v['thumbs'][0]: False for v in visits if v.get('thumbs')}
        files.update({p['thumbs'][0]: True for p in posts if p.get('thumbs')})
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(_encode, files.items()))
    except Exception as exc:
        logger.warning('Превью: %s', exc)


__all__ = ['prepare_variants', 'variant']
