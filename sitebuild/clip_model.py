"""Локальный CLIP для галереи. Вызывается в отдельном окружении сборки."""

import hashlib
import json
import logging
from pathlib import Path
import subprocess
import sys

logger = logging.getLogger("build_site")

# Подписи для сопоставления с изображением. Текст поста не передаётся модели.
_PROMPTS = {
    "landscape": ["a landscape painting of rural countryside", "a painting of trees, meadows and fields",
                  "a painting of a natural landscape outdoors", "a landscape painting of a forest"],
    "people": ["a painting of people", "a painting featuring men or women", "a painting of a person",
               "a painting showing people engaged in daily activities"],
    "city": ["a cityscape painting", "a painting of a street in a town", "a painting of urban architecture and buildings",
             "a painting of a city square with crowds"],
    "night": ["a nocturne painting at night", "a painting of the moon in the night sky",
              "a nighttime painting of lights in the dark"],
    "water": ["a painting of a river or a lake", "a painting of a stream with reflections in the water",
              "a seascape painting of the coast and the sea", "a painting of boats on the water"],
    "winter": ["a winter painting of a snowy scene", "a painting of a snow covered landscape",
               "a painting of snow on the ground in winter"],
    "portrait": ["a portrait painting of a person", "a classical painted portrait of a man or a woman",
                 "a painting of a face, head and shoulders"],
    "animals": ["a painting featuring an animal", "a painting of horses", "a painting of farm animals grazing",
                "a painting of a dog or a cat", "a painting featuring birds"],
    "mountains": ["a painting of mountain peaks", "a mountain landscape painting", "a painting of an alpine valley"],
    "interior": ["an interior painting of a room", "a painting of people indoors",
                 "a painting depicting the inside of a building with furniture"],
    "bridges": ["a painting of a bridge over a river", "a painting of a stone bridge or aqueduct with arches",
                "a painting of a footbridge"],
    "paris": ["a painting of Paris, France", "a painting of a Parisian boulevard", "a painting of the Seine river in Paris"],
    "still-life": ["a still life painting", "a painting of a bouquet of flowers in a vase",
                   "a still life painting of fruit on a table"],
}


def _session(path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _unit(a):
    import numpy as np

    return a / np.linalg.norm(a, axis=-1, keepdims=True).clip(min=1e-8)


def _labels(folder, groups=_PROMPTS):
    import numpy as np
    from tokenizers import Tokenizer

    stamp = hashlib.sha256(json.dumps([_FILES, groups], sort_keys=False).encode()).hexdigest()
    cached = folder / ("prompts-" + stamp + ".npy")
    try:
        labels = np.load(cached, allow_pickle=False)
        if labels.shape == (len(groups), 512) and labels.dtype == np.float32 and np.isfinite(labels).all():
            return labels
    except (OSError, EOFError, ValueError):
        pass
    encoder = _session(folder / "text_model_quantized.onnx")
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    labels = []
    for prompts in groups.values():
        vectors = []
        for prompt in prompts:
            tokens = tokenizer.encode(prompt)
            inputs = {"input_ids": np.asarray([tokens.ids], dtype=np.int64)}
            vectors.append(encoder.run(["text_embeds"], inputs)[0][0])
        labels.append(_unit(_unit(np.array(vectors)).mean(axis=0)))
    labels = np.array(labels)
    try:
        np.save(cached, labels, allow_pickle=False)
    except OSError:
        pass
    return labels


def _image_vector(encoder, path):
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src).convert("RGB")
        image = ImageOps.fit(image, (224, 224), method=Image.Resampling.BICUBIC)
        pixels = np.asarray(image, dtype=np.float32) / 255.0
    pixels = (pixels - [0.48145466, 0.4578275, 0.40821073]) / [0.26862954, 0.26130258, 0.27577711]
    batch = pixels.transpose(2, 0, 1)[None].astype(np.float32)
    return _unit(encoder.run(["image_embeds"], {"pixel_values": batch})[0][0])


_ROOT = Path(__file__).resolve().parents[1]
_FOLDER = _ROOT / ".opa-cache" / "clip"
_PYTHON = _FOLDER / "env" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/"
_FILES = {
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
}


def _download(key, target, expected):
    import tempfile
    from urllib.request import urlopen

    logger.info("Загружаю CLIP в локальный кэш: %s", target.name)
    tmp = None
    try:
        with urlopen(_URL + key, timeout=60) as response:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
                tmp = Path(out.name)
                digest = hashlib.sha256()
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
                    digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f"Контрольная сумма CLIP не совпадает: {key}")
        tmp.replace(target)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _prepare(allow_install):
    requirements = _ROOT / "requirements-topics.txt"
    version = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = _FOLDER / "installed.txt"
    if not (_PYTHON.is_file() and marker.is_file() and marker.read_text("ascii") == version):
        if not allow_install:
            raise RuntimeError("Установка CLIP отключена (--no-update)")
        logger.info("Подготавливаю отдельное окружение CLIP в %s", _FOLDER)
        if not _PYTHON.is_file():
            subprocess.run([sys.executable, "-m", "venv", str(_FOLDER / "env")], check=True, timeout=180)
        subprocess.run([str(_PYTHON), "-m", "pip", "install", "--disable-pip-version-check",
                        "--only-binary=:all:", "-r", str(requirements)], check=True, timeout=600)
        marker.write_text(version, encoding="ascii")
    for key, expected in _FILES.items():
        path = _FOLDER / Path(key).name
        if path.is_file():
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                    continue
        if not allow_install:
            raise RuntimeError(f"Нет проверенного файла CLIP {path.name} (--no-update)")
        _download(key, path, expected)


def _run(paths, allow_install, mode):
    _prepare(allow_install)
    result = subprocess.run(
        [str(_PYTHON), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), mode],
        input=json.dumps([str(p) for p in paths]), stdout=subprocess.PIPE,
        encoding="utf-8", check=True, timeout=120 + 10 * len(paths),
    )
    data = json.loads(result.stdout)
    if not isinstance(data, list) or len(data) != len(paths):
        raise ValueError("Неполный ответ локальной модели CLIP")
    return data


def score_images(paths, *, allow_install=True):
    """Только подготовка может обращаться к сети. Распознавание идёт на CPU."""
    return _run(paths, allow_install, "topics")


def nearest_images(paths, *, allow_install=True):
    """Номера ближайших изображений в том же списке, без самой работы."""
    return _run(paths, allow_install, "neighbors")


def _vectors(paths):
    import numpy as np

    # Оба режима используют один и тот же визуальный вектор. При изменении
    # подготовки изображений или модели меняем версию каталога и индекса.
    folder = _FOLDER / "vectors-v1"
    encoder = None
    for path in paths:
        try:
            with open(path, "rb") as stream:
                key = hashlib.file_digest(stream, "sha256").hexdigest()
            cache = folder / (key + ".npy")
            try:
                vector = np.load(cache, allow_pickle=False)
                if vector.shape == (512,) and vector.dtype == np.float32 and np.isfinite(vector).all():
                    yield vector
                    continue
            except (OSError, EOFError, ValueError):
                pass
            if encoder is None:
                encoder = _session(_FOLDER / "vision_model_quantized.onnx")
            vector = _image_vector(encoder, path)
            try:
                folder.mkdir(exist_ok=True)
                np.save(cache, vector, allow_pickle=False)
            except OSError:
                pass  # Кэш необязателен, например при проверке с доступом только на чтение.
            yield vector
        except Exception as exc:
            print(f"CLIP: {Path(path).name}: {exc}", file=sys.stderr)
            yield None


def _neighbors(vectors):
    import numpy as np

    valid = [i for i, vector in enumerate(vectors) if vector is not None]
    result = [None] * len(vectors)
    if valid:
        matrix = np.stack([vectors[i] for i in valid])
        for i in valid:
            # Векторы единичной длины. Скалярное произведение — косинусное сходство.
            order = np.argsort(-(matrix @ vectors[i]), kind="stable")
            result[i] = [valid[j] for j in order[:7] if valid[j] != i][:6]
    return result


# Порядок трёх групп и словарь соответствуют docs/discovery.js.
_SCENES = ("sunrise early morning", "daylight at noon", "evening sunset dusk", "night moonlit",
           "sunny clear blue sky", "overcast cloudy sky", "rain wet street", "snowfall snow", "fog mist",
           "peaceful quiet serene", "joyful cheerful happy", "sad melancholy lonely", "dramatic ominous",
           "rural village cottages", "winter", "spring blossom", "summer", "autumn leaves",
           "forest trees", "sea waves", "river lake", "mountain peaks", "city streets",
           "portrait person", "flowers", "horses", "boats ships", "bridge", "church cathedral",
           "indoor room interior", "children playing", "garden park", "fields meadows", "still life")


def _discovery(paths):
    import base64
    import numpy as np
    from PIL import Image, ImageOps

    labels = _labels(_FOLDER, {s: ["a painting of a " + s + " scene", "fine art depicting " + s]
                              for s in _SCENES})
    vectors = list(_vectors(paths))
    matrix = np.stack([v if v is not None else np.zeros(512, dtype=np.float32) for v in vectors])
    scores = matrix @ labels.T
    valid = scores[[v is not None for v in vectors]]
    if not len(valid):
        return [None] * len(paths)
    z = (scores - valid.mean(axis=0)) / np.maximum(valid.std(axis=0), .008)
    rows = []
    for i, path in enumerate(paths):
        if vectors[i] is None:
            rows.append(None)
            continue
        with Image.open(path) as im:
            pixels = ImageOps.exif_transpose(im).convert("RGB").resize((8, 8), Image.Resampling.BOX)
        # Для изображения с устройства ищем опорные примеры по композиции и цвету.
        rows.append(dict(rgb=base64.b64encode(pixels.tobytes()).decode(),
                         v=base64.b64encode(np.clip(np.rint(matrix[i] * 260), -127, 127).astype("i1")).decode(),
                         z=np.rint(z[i] * 10).astype(int).tolist(),
                         tags=[a + int(np.argmax(scores[i, a:b])) for a, b in ((0, 4), (4, 9), (9, 13))],
                         similar=np.flatnonzero(matrix[:i] @ matrix[i] > .965).tolist()))
    return rows


def _worker():
    paths = json.load(sys.stdin)
    if sys.argv[1] == "discovery":
        result = _discovery(paths)
    elif sys.argv[1] == "neighbors":
        result = _neighbors(list(_vectors(paths)))
    else:
        labels = _labels(_FOLDER)
        result = []
        for vector in _vectors(paths):
            if vector is None:
                result.append(None)
                continue
            similarity = labels @ vector
            relative = (similarity - similarity.mean()) * 100
            result.append(dict(zip(_PROMPTS, relative.tolist())))
    json.dump(result, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    _worker()


__all__ = ["score_images", "nearest_images"]
