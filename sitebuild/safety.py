"""Безопасная атомарная запись JSON и отбор путей перед отправкой."""

import json
import os
from pathlib import Path
import shutil
import tempfile


def atomic_json(path, data, backup=True):
    """Атомарная замена JSON с необязательной резервной копией."""
    target = Path(path)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        raise ValueError(f"Refusing symlink: {target}")
    tmp = backup_tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=target.parent, prefix="." + target.name + ".",
                                         suffix=".tmp", delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if target.exists():
            shutil.copymode(target, tmp)
            if backup:
                with target.open(encoding="utf-8") as old:
                    json.load(old)
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False,
                                                 prefix="." + target.name + ".",
                                                 suffix=".tmp") as back:
                    backup_tmp = Path(back.name)
                shutil.copyfile(target, backup_tmp)
                os.replace(backup_tmp, target.with_name(target.name + ".bak"))
        os.replace(tmp, target)
    finally:
        for item in (tmp, backup_tmp):
            if item is not None:
                item.unlink(missing_ok=True)


# Отсекаем типовые приватные конфиги, ключи и бинарные базы. Это именно
# дополнительная страховка: секреты не следует хранить даже в рабочей копии Git.
_BLOCKED_DIRS = frozenset({
    ".git", ".opa-cache", "node_modules", "__pycache__", ".venv", "venv", ".conda",
    ".idea", ".vscode", "hires", "output", ".aws", ".ssh", ".secrets",
    ".terraform", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", "__macosx",
})
_BLOCKED_NAMES = frozenset({
    ".npmrc", ".pypirc", ".netrc", ".htpasswd", ".envrc", ".ds_store",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "credentials.json",
    "service-account.json", "service_account.json", "secrets.json", "token.json",
})
_BLOCKED_ENDINGS = (
    ".session", ".session-journal", ".session-wal", ".session-shm", ".key", ".pem", ".secret",
    ".bak", ".tmp", ".pyc", ".pyo", ".orig", ".rej", ".zip", "~",
    ".p12", ".pfx", ".jks", ".keystore", ".sqlite", ".sqlite3", ".db",
    ".log",
)


def publishable(path):
    """Разрешены только относительные пути без типичных секретов/кэшей."""
    normalized = os.fspath(path).replace("\\", "/")
    parts = normalized.split("/")
    if (not normalized or normalized.startswith("/") or ":" in parts[0]
            or any(p in {"", ".", ".."} for p in parts)):
        return False
    if any(part.lower() in _BLOCKED_DIRS for part in parts[:-1]):
        return False
    if normalized.startswith("docs/_unused/"):
        return False
    for part in parts:
        low = part.lower()
        if low.startswith(("_backup_", "._")) or ".bak-" in low or ".bak_" in low:
            return False
        if low == ".env" or low.startswith(".env."):
            return False
        if low in _BLOCKED_NAMES or low.endswith(_BLOCKED_ENDINGS):
            return False
        if ".log." in low:
            return False
    return True


__all__ = ["atomic_json", "publishable"]
