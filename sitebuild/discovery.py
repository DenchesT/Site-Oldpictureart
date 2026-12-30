"""Публичные признаки картин. Вектор запроса посетителя остаётся в браузере."""
import hashlib
import json
import logging
from pathlib import Path

from .clip_model import _run
from .safety import write_generated
from .topics import local_image

logger = logging.getLogger("build_site")


def prepare_discovery(posts, directory, *, allow_install=True):
    try:
        folder = Path(directory)
        target = folder / 'discovery-data.js'
        cache = folder.parent / '.opa-cache' / 'discovery.json'
        inputs = {str(p['id']): path for p in posts if (path := local_image(p, folder))}
        stamp = hashlib.sha256(Path(__file__).with_name('clip_model.py').read_bytes())
        for key, path in inputs.items():
            stamp.update(f'{key}:{path.name}:{path.stat().st_size}:{path.stat().st_mtime_ns}'.encode())
        if not inputs:
            return []
        signature = stamp.hexdigest()
        if target.exists() and cache.exists():
            try:
                previous = json.loads(cache.read_text('utf8'))
                if previous.get('signature') == signature:
                    return previous['duplicates']
            except (OSError, KeyError, ValueError):
                pass
        rows = _run(list(inputs.values()), allow_install, 'discovery')
        ids = list(inputs)
        duplicates = [(ids[i], ids[j]) for i, row in enumerate(rows) if row for j in row.pop('similar')]
        data = {k: row for k, row in zip(ids, rows) if row}
        if data:
            write_generated(target, 'window.OPA_DISCOVERY=' + json.dumps(data, separators=(',', ':')) + ';\n')
            cache.parent.mkdir(parents=True, exist_ok=True)
            write_generated(cache, json.dumps({'signature': signature if len(data) == len(ids) else '',
                                                'duplicates': duplicates}))
        return duplicates
    except Exception as exc:
        logger.warning("Визуальный индекс не обновлён (%s). Сохраняю предыдущий.", exc)
        return []


__all__ = ['prepare_discovery']
