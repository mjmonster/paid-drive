"""Encrypts what the database must keep but nobody may read from it, such as an API key.

The secret is made on first use and lives in its own file beside the database, never in it. Backups
(scripts/backup.py) hold only the database, so a leaked backup cannot be opened. Someone who can read
the server's whole data folder can: this protects copies of the database, not a broken-into server.
"""
import hashlib
import hmac
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, path: Path):
        self.path = path

    def _fernet(self, create=False):
        if create and not self.path.exists():
            partial = self.path.with_suffix(".partial")
            partial.unlink(missing_ok=True)
            with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(Fernet.generate_key())
                file.flush()
                os.fsync(file.fileno())
            os.replace(partial, self.path)
        return Fernet(self.path.read_bytes().strip())

    def lock(self, text: str) -> str:
        return self._fernet(create=True).encrypt(text.encode()).decode()

    def mark(self, kind: str, text: str) -> str:
        """Always the same for the same text, and of no use without the secret (HMAC): to find or compare what must not be
        readable. ``kind`` keeps marks made for different things apart."""
        self._fernet(create=True)
        return hmac.new(self.path.read_bytes().strip(), f"{kind}:{text}".encode(), hashlib.sha256).hexdigest()

    def open(self, locked: str) -> str | None:
        """None when the secret file is gone or is another one, e.g. after restoring a backup on a new server."""
        try:
            return self._fernet().decrypt(locked.encode()).decode()
        except (OSError, ValueError, InvalidToken):
            return None
