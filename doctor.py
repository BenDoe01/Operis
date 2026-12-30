"""Read-only local preflight; never prints configuration values or credentials."""

import argparse, importlib.metadata, json, os, shutil, sqlite3, sys
from pathlib import Path
from zoneinfo import ZoneInfo
from version import VERSION


def diagnose(db=None, key=None):
    db = Path(
        db
        or os.environ.get(
            "OPERIS_DB", str(Path(__file__).resolve().parent / "data" / "operis.sqlite3")
        )
    )
    key = Path(key or os.environ.get("OPERIS_VAULT_KEY_FILE", str(db) + ".vault.key"))
    checks = []

    def add(name, status, detail):
        checks.append({"check": name, "status": status, "detail": detail})

    add(
        "Python",
        "ok" if sys.version_info[:2] >= (3, 12) else "error",
        "Python " + str(sys.version_info.major) + "." + str(sys.version_info.minor),
    )
    try:
        version = importlib.metadata.version("cryptography")
        add("cryptography", "ok", "Version installée : " + version)
    except importlib.metadata.PackageNotFoundError:
        add("cryptography", "error", "Dépendance absente.")
    try:
        ZoneInfo("Europe/Paris")
        add("Fuseaux horaires", "ok", "Données IANA accessibles.")
    except Exception:
        add("Fuseaux horaires", "error", "Installer tzdata.")
    for tool in ("pdftotext", "pdftoppm", "tesseract"):
        add(
            tool,
            "ok" if shutil.which(tool) else "warning",
            "Disponible." if shutil.which(tool) else "Extraction correspondante indisponible.",
        )
    if not db.exists():
        add("Base", "warning", "Base absente : initialisation nécessaire.")
    else:
        try:
            with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3) as c:
                ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                add("Base", "ok" if ok else "error", "Contrôle SQLite en lecture seule.")
        except (sqlite3.Error, OSError, ValueError):
            add("Base", "error", "Base inaccessible ou contrôle impossible.")
    if not key.exists():
        add(
            "Coffre",
            "error" if db.exists() and _has_encrypted_data(db) else "warning",
            "Clé absente ; vérifier avant démarrage.",
        )
    else:
        try:
            from vault import Vault, VaultError

            vault = Vault(key, existing=True)
            valid = False
            if db.exists():
                with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3) as c:
                    if c.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vault_check'"
                    ).fetchone():
                        row = c.execute("SELECT seal FROM vault_check WHERE id=1").fetchone()
                        valid = bool(row and vault.open(row[0], "operis:vault-check") == "operis")
            add(
                "Coffre",
                "ok" if valid else "warning",
                "Clé confirmée."
                if valid
                else "Ancienne base ou initialisation incomplète. Vérifier la sauvegarde.",
            )
        except (OSError, ValueError, sqlite3.Error, ImportError, RuntimeError) as e:
            add("Coffre", "error", "Impossible de confirmer la clé.")
        except VaultError:
            add(
                "Coffre",
                "error",
                "La clé ne correspond pas au coffre ou ses permissions sont insuffisantes.",
            )
    for role, env, write in (
        ("Arrivée", "OPERIS_INBOX_ROOT", False),
        ("Consultation", "OPERIS_EXPORT_ROOT", True),
        ("NAS", "OPERIS_NAS_ROOT", False),
    ):
        value = os.environ.get(env)
        if not value:
            add(role, "info", "Montage facultatif non configuré.")
            continue
        ok = os.path.isdir(value) and os.access(
            value, os.R_OK | os.X_OK | (os.W_OK if write else 0)
        )
        add(
            role,
            "ok" if ok else "error",
            "Montage accessible." if ok else "Montage absent ou permissions insuffisantes.",
        )
    return {
        "version": VERSION,
        "ok": not any(x["status"] == "error" for x in checks),
        "checks": checks,
        "notice": "Le diagnostic ne valide ni Docker, ni le réseau, ni les ACL distantes, ni la sécurité.",
    }


def _has_encrypted_data(db):
    try:
        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3) as c:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return any(
                c.execute("SELECT 1 FROM " + t + " LIMIT 1").fetchone()
                for t in (
                    "document_versions",
                    "integration_settings",
                    "ai_calls",
                    "oauth_states",
                    "vault_check",
                )
                if t in tables
            )
    except (sqlite3.Error, OSError, ValueError):
        return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db")
    p.add_argument("--key")
    a = p.parse_args()
    result = diagnose(a.db, a.key)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)
