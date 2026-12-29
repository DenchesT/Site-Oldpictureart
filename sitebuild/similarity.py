"""Визуальные соседи для карточек. На GitHub достаточно списка ID, без модели."""

from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path

from .clip_model import nearest_images
from .safety import write_generated
from .topics import local_image

_INDEX = Path(__file__).resolve().parents[1] / "gallery_similar.json"
logger = logging.getLogger("build_site")


@lru_cache(maxsize=1)
def _load():
    try:
        return json.loads(_INDEX.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def prepare_similar(posts, directory, *, allow_install=True):
    """Пересчитать соседей только после добавления, удаления или замены работы."""
    try:
        inputs = {}
        checksum = hashlib.sha256(b"clip-vit-b32-q8-v1")
        for post in sorted(posts, key=lambda p: str(p["id"])):
            path = local_image(post, Path(directory))
            if path:
                key = str(post["id"])
                inputs[key] = path
                with path.open("rb") as stream:
                    checksum.update(key.encode("ascii") + b":" + hashlib.file_digest(stream, "sha256").digest())
        signature = checksum.hexdigest()
        if _load().get("signature") == signature or not inputs:
            return

        ids = list(inputs)
        logger.info("Подбор похожих картин по изображениям CLIP (%d)", len(ids))
        neighbors = nearest_images(list(inputs.values()), allow_install=allow_install)
        related = {key: [ids[i] for i in row] for key, row in zip(ids, neighbors) if row is not None}
        if not related:
            raise ValueError("Нет пригодных изображений")
        if len(related) < len(ids):
            signature = ""  # Повторить пропущенные при следующей сборке.
        payload = {"signature": signature, "related": related}
        write_generated(_INDEX, json.dumps(payload, indent=2) + "\n")
        _load.cache_clear()
    except Exception as exc:
        logger.warning("Подбор по изображению недоступен (%s). Сохраняю прежние рекомендации.", exc)


def visual_matches(post, all_posts):
    """ID остаются стабильными при изменении имён страниц."""
    pid = str(post.get("id"))
    by_id = {str(item.get("id")): item for item in all_posts}
    matches = _load().get("related", {}).get(pid, [])
    return [by_id[key] for key in matches if key != pid and key in by_id and by_id[key].get("filename")]


__all__ = ["prepare_similar", "visual_matches"]
