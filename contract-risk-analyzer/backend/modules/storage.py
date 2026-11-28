"""
storage.py — Private, encrypted contract file storage
Contract Risk Analyzer System
backend/modules/storage.py

Rules:
  * Files live under config.STORAGE_DIR, which is never served statically.
  * File names are server-generated (<user_id>/<random>.enc); the client's
    filename is stored only in the database, so path traversal is impossible.
  * Contents are encrypted with Fernet (AES-128-CBC + HMAC) before touching disk.
  * Access happens only through authorized API endpoints, never by URL.
"""

import logging
import os
import shutil
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

import config

logger = logging.getLogger(__name__)

_fernet = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is not None:
        return _fernet

    key = config.ENCRYPTION_KEY
    if not key:
        # Dev convenience only: create a key file once and reuse it.
        if config.DEV_KEY_FILE.exists():
            key = config.DEV_KEY_FILE.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            config.DEV_KEY_FILE.write_text(key)
            logger.warning(
                "CONTRACT_ENCRYPTION_KEY is not set — generated a dev key at '%s'. "
                "Set the env var for anything beyond local development, and back the "
                "key up: without it stored contracts cannot be decrypted.",
                config.DEV_KEY_FILE,
            )
    _fernet = Fernet(key.encode() if isinstance(key, str) else key)
    return _fernet


def _resolve(stored_key: str) -> Path:
    """Map a stored key to an absolute path and refuse anything outside STORAGE_DIR."""
    root = config.STORAGE_DIR.resolve()
    path = (root / stored_key).resolve()
    if root != path and root not in path.parents:
        raise ValueError("Invalid storage key.")
    return path


def save_file(user_id: str, data: bytes) -> str:
    """Encrypt and store bytes. Returns the stored_key to save in the database."""
    stored_key = f"{user_id}/{uuid.uuid4().hex}.enc"
    path = _resolve(stored_key)
    path.parent.mkdir(parents=True, exist_ok=True)

    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(_get_fernet().encrypt(data))
    os.replace(tmp, path)                      # atomic: no half-written files
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass                                   # not supported on every OS (Windows)
    return stored_key


def read_file(stored_key: str) -> bytes:
    """Return the decrypted bytes. Raises FileNotFoundError if the file is gone."""
    path = _resolve(stored_key)
    try:
        return _get_fernet().decrypt(path.read_bytes())
    except InvalidToken as e:
        raise RuntimeError("Stored file could not be decrypted (wrong key?).") from e


def delete_file(stored_key: str) -> None:
    try:
        _resolve(stored_key).unlink(missing_ok=True)
    except Exception as e:                     # never let cleanup break a request
        logger.warning("Could not delete stored file '%s': %s", stored_key, e)


def delete_user_dir(user_id: str) -> None:
    try:
        target = _resolve(user_id)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    except Exception as e:
        logger.warning("Could not delete storage folder for user '%s': %s", user_id, e)
