"""Темы картин. Разметка вручную имеет приоритет, распознавание нужно только при загрузке."""

from functools import lru_cache
import hashlib
import json
import logging
import math
from pathlib import Path
import re

from .clip_model import score_images

logger = logging.getLogger("build_site")
_ROOT = Path(__file__).resolve().parents[1]
_MODEL = "clip-vit-b32-q8-v1"

TOPICS = {
    "landscape": "Пейзажи",
    "people": "Люди",
    "city": "Города",
    "night": "Ночь",
    "water": "У воды",
    "winter": "Зима",
    "portrait": "Портреты",
    "animals": "Животные",
    "mountains": "Горы",
    "interior": "Интерьеры",
    "bridges": "Мосты",
    "paris": "Париж",
    "still-life": "Натюрморты",
}
_TAGS = {
    "landscape": {"пейзаж", "пейзажи", "марина", "landscape"},
    "people": {"портрет", "люди", "портреты", "portrait"},
    "city": {"город", "города", "городскойпейзаж", "cityscape"},
    "night": {"ночь", "ноктюрн", "ночнойпейзаж", "nocturne"},
    "water": {"вода", "река", "море", "озеро", "марина", "побережье", "seascape"},
    "winter": {"зима", "снег", "зимнийпейзаж", "winter"},
    "portrait": {"портрет", "портреты", "автопортрет", "portrait"},
    "animals": {"животные", "анималистика", "лошади", "птицы", "animals"},
    "mountains": {"горы", "горныйпейзаж", "альпы", "mountains"},
    "interior": {"интерьер", "интерьеры", "мастерская", "interior"},
    "bridges": {"мост", "мосты", "акведук", "bridge"},
    "paris": {"париж", "paris"},
    "still-life": {"натюрморт", "натюрморты", "stilllife"},
}

# Относительное сходство CLIP, пороги подобраны на размеченных работах собрания.
# В названии ищем предмет картины. В описании то же слово лишь подкрепляет
# визуальное совпадение, поскольку оно может относиться к биографии художника.
_RULES = {
    "landscape": (0.85, r"пейзаж\w*|роща|лес(?:у|ом|а)?|landscape|paysage"),
    "people": (1.2, r"люди|женщин\w*|девушк\w*|мужчин\w*|дети|крестьян\w*|мальчик\w*|девочк\w*"),
    "city": (1.1, r"город\w*|улиц\w*|проспект\w*|площад[ьи]|бульвар\w*|street|boulevard|rue"),
    "night": (2.5, r"ноч[ьи]|ночн\w*|лунн\w*|ноктюрн|night|nocturne|nuit"),
    "water": (0.8, r"рек[аиуеой]+|речк\w*|озер[оаеу]|мор[еяю]|морск\w*|залив\w*|фьорд\w*|пруд\w*|"
                   r"берег\w*|ручей|водопад\w*|побережь\w*|river|sea|lake|plage|marina"),
    "winter": (2.8, r"зим[аыуе]|зимой|зимн\w*|снег\w*|снежн\w*|winter|hiver|neige|snow"),
    "portrait": (1.3, r"(?:авто)?портрет\w*|portrait|self-portrait"),
    "animals": (2.1, r"животны\w*|лошад\w*|кон(?:ь|и|я|ю|ем|ей|ях|ями)|коз[аыоуе]|козами|овец|овц\w*|коров\w*|"
                     r"собак\w*|кошк\w*|птиц\w*|сорок[аи]|horses?|dog|cat|sheep"),
    "mountains": (2.25, r"гор[аыеу]|горах|горн\w*|альп\w*|mountains?|montagne\w*"),
    "interior": (2.85, r"интерьер\w*|комнат\w*|мастерск[ао]\w*|interior|atelier"),
    "bridges": (4.1, r"мост(?:ы|а|у|ом|ик\w*)?|акведук\w*|bridge|pont|aqueduc\w*"),
    "paris": (None, r"париж(?:а|е|у|ем|ск\w*)?|paris|parijs|лувр[ае]?|louvre|place des pyramides|площадь согласия"),
    "still-life": (4.25, r"натюрморт\w*|still life|nature morte|букет\w*|ваза с цветами"),
}


@lru_cache(maxsize=1)
def _overrides():
    file = _ROOT / "gallery_overrides.json"
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    names = {label: key for key, label in TOPICS.items()}
    result = {}
    for pid, values in data.items():
        if not pid.isdecimal() or not isinstance(values, list) or any(t not in names for t in values):
            raise ValueError(f"{file.name}: проверьте ID и названия тем в строке {pid}")
        result[pid] = {names[t] for t in values}
    return result


def _classify(post, scores):
    tags = {tag.lower().strip("#") for tag in post.get("tags", [])}
    title = (post.get("title") or "").lower().replace("ё", "е")
    description = (post.get("description") or "").lower().replace("ё", "е")[:1000]
    found = set()
    for key, (threshold, pattern) in _RULES.items():
        words = rf"\b(?:{pattern})\b"
        if tags & _TAGS[key] or re.search(words, title):
            found.add(key)
            continue
        if key == "paris":
            # Облик города сам по себе недостаточен для географической привязки.
            if scores.get("paris", 0) >= 2 and re.search(
                r"\b(?:вид на париж|парижск\w+ (?:улиц|площад|бульвар|квартал)|"
                r"округе парижа|улице [\w-]+ в париже|изображен[аы]? (?:центр )?париж\b)", description
            ) and not re.search(r"\b(?:берлин\w*|berlin|лондон\w*|london|москв\w*)\b", title):
                found.add(key)
            continue
        bonus = 0.75 if re.search(words, description) else 0
        if key in scores and scores[key] >= threshold - bonus:
            found.add(key)
    if "animals" in found and "portrait" in found and "people" not in found:
        if not re.search(r"\b(?:авто)?портрет\w*|\bportrait\b", title) and not tags & _TAGS["portrait"]:
            found.discard("portrait")
    if "portrait" in found:
        found.add("people")
    return found


def topics_for(post):
    selected = _overrides().get(str(post.get("id", "")))
    if selected is None:
        scores = (post.get("auto_topics") or {}).get("scores")
        selected = _classify(post, scores if _valid(scores) else {})
    return [key for key in TOPICS if key in selected]


def local_image(post, directory):
    base = (directory / "images").resolve()
    for field in ("thumbs", "views", "images"):
        files = post.get(field)
        if not isinstance(files, list) or not files or not isinstance(files[0], str):
            continue
        relative = Path(files[0])
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            continue
        path = (directory / relative).resolve()
        if path.is_relative_to(base) and path.is_file():
            return path
    return None


def prepare_topics(posts, directory, *, allow_install=True):
    """Сохранить оценки новых картин до записи posts_meta.json. При сбое повторить на следующей сборке."""
    manual = _overrides()
    pending = []
    for post in posts:
        if str(post["id"]) in manual:
            continue
        try:
            path = local_image(post, Path(directory))
            if not path:
                raise FileNotFoundError("нет репродукции")
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        except (OSError, ValueError) as exc:
            logger.warning("Темы картины %s: %s", post["id"], exc)
            continue
        old = post.get("auto_topics") or {}
        if old.get("model") == _MODEL and old.get("image") == digest and _valid(old.get("scores")):
            continue
        if old.get("image") != digest:
            post.pop("auto_topics", None)
        pending.append((post, path, digest))
    if not pending:
        return

    logger.info("Распределение картин по темам (локальный CLIP): %d", len(pending))
    try:
        results = score_images([path for _, path, _ in pending], allow_install=allow_install)
    except Exception as exc:
        logger.warning("CLIP недоступен (%s). Использую сохранённые темы, названия и теги. "
                       "Повтор при следующем запуске.", exc)
        return
    for (post, _, digest), scores in zip(pending, results):
        if not _valid(scores):
            logger.warning("CLIP не смог разобрать картину %s. Повтор при следующей сборке.", post["id"])
            continue
        post["auto_topics"] = {"model": _MODEL, "image": digest,
                               "scores": {k: round(scores[k], 3) for k in TOPICS}}
        names = ", ".join(TOPICS[k] for k in topics_for(post))
        logger.info("Картина %s — %s: %s", post["id"], post.get("title", ""), names or "только «Все»")


def _valid(scores):
    return (isinstance(scores, dict) and scores.keys() == TOPICS.keys()
            and all(isinstance(s, (float, int)) and math.isfinite(s) for s in scores.values()))


__all__ = ["TOPICS", "local_image", "prepare_topics", "topics_for"]
