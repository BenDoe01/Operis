"""Authenticated encryption of connector credentials and cached IA output.
Key is a separate 32-byte file, never in the SQLite database. AGPL-3.0.
"""

import base64, hashlib, hmac, os, stat
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag


class VaultError(Exception):
    pass


class Vault:
    def __init__(self, path, existing=False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            if existing:
                raise VaultError(
                    "Clé du coffre absente. Restaurer la clé d'origine ; aucune réinitialisation automatique."
                )
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                try:
                    os.write(fd, os.urandom(32))
                    os.fsync(fd)
                finally:
                    os.close(fd)
            except FileExistsError:
                pass
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
                raise VaultError("Clé du coffre : fichier ordinaire privé (0600) requis.")
            self.key = os.read(fd, 33)
        finally:
            os.close(fd)
        if len(self.key) != 32:
            raise VaultError("Clé du coffre invalide.")
        self.cipher = AESGCM(self.key)

    def seal(self, value, context):
        nonce = os.urandom(12)
        return (
            "v1:"
            + base64.urlsafe_b64encode(
                nonce + self.cipher.encrypt(nonce, value.encode(), context.encode())
            ).decode()
        )

    def open(self, value, context):
        try:
            if not isinstance(value, str) or not value.startswith("v1:"):
                raise ValueError()
            b = base64.urlsafe_b64decode(value[3:])
            return self.cipher.decrypt(b[:12], b[12:], context.encode()).decode()
        except (ValueError, InvalidTag, UnicodeError):
            raise VaultError("Coffre inaccessible ou données altérées ; vérifier la clé.")

    def fingerprint(self, value):
        return hmac.new(self.key, b"cache\0" + value.encode(), hashlib.sha256).hexdigest()
