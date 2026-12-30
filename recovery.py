"""Private, offline recovery of verified snapshots. Never replace existing volumes."""

from contextlib import ExitStack, closing
from pathlib import Path
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from vault import Vault


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def stream_backup(store, key, verify, part):
    """Use a private on-volume temporary snapshot. Never write secrets to a TTY."""
    if sys.stdout.isatty():
        raise ValueError("Rediriger impérativement vers un fichier privé.")
    vault = Vault(key, existing=True)
    if part == "key":
        sys.stdout.buffer.write(vault.key)
        return
    with tempfile.TemporaryDirectory(dir=Path(store.path).parent) as tmp:
        snapshot = Path(tmp) / "copy.sqlite3"
        with store.db() as source, closing(sqlite3.connect(snapshot)) as dest:
            source.backup(dest)
        result = verify(snapshot, key)
        if not result["key_confirmed"]:
            raise ValueError("Couple base et clé non vérifiable.")
        with snapshot.open("rb") as fp:
            shutil.copyfileobj(fp, sys.stdout.buffer)


def restore_stream(stream, db, key, verify, *, check_only=False):
    """Input is the original 32-byte key followed by a standalone SQLite backup.
    Private temporary files are verified before publication on their own volumes.
    An interrupted publication can leave only a key, never a DB without a key.
    """
    db, key = Path(db), Path(key)
    if not check_only:
        for path in (db, key, *(Path(str(db) + s) for s in ("-wal", "-shm", "-journal"))):
            if os.path.lexists(path):
                raise FileExistsError("Destination occupée.")
    if not db.parent.is_dir() or not key.parent.is_dir():
        raise FileNotFoundError("Volumes absents.")
    with ExitStack() as stack:
        tmpdb = (
            Path(stack.enter_context(tempfile.TemporaryDirectory(dir=db.parent)))
            / "restore.sqlite3"
        )
        tmpkey = (
            Path(stack.enter_context(tempfile.TemporaryDirectory(dir=key.parent))) / "restore.key"
        )
        secret = stream.read(32)
        if len(secret) != 32:
            raise ValueError("Flux incomplet.")
        with tmpkey.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(secret)
            f.flush()
            os.fsync(f.fileno())
        with tmpdb.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            shutil.copyfileobj(stream, f)
        report = verify(tmpdb, tmpkey)
        if check_only:
            return dict(report, restored=False)
        if not report["key_confirmed"]:
            raise ValueError("Clé non vérifiable.")
        with closing(sqlite3.connect(tmpdb)) as conn, conn:
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "document_automation" in tables:
                conn.execute("UPDATE document_automation SET enabled=0")
            if "oauth_states" in tables:
                conn.execute("DELETE FROM oauth_states")
            if "ai_calls" in tables:
                conn.execute("UPDATE ai_calls SET status='failed' WHERE status='pending'")
        verify(tmpdb, tmpkey)
        with tmpdb.open("rb") as f:
            os.fsync(f.fileno())
        os.link(tmpkey, key)
        try:
            sync_dir(key.parent)
            os.link(tmpdb, db)
        except BaseException:
            if key.exists() and key.samefile(tmpkey) and not db.exists():
                key.unlink()
            raise
        sync_dir(db.parent)
        return dict(report, restored=True, automation="paused")
