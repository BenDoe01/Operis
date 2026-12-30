"""Private, opt-in, read-only ingestion and versioned consultation exports. AGPL-3.0."""

import base64, datetime as dt, hashlib, json, os, re, stat, threading, time
from pathlib import Path
from connectors import safe_fd, ConnectorError
import advanced
from tree_export import export_tree


def need(store, condition, message, status=400):
    from sys import modules

    modules[store.__class__.__module__].require(condition, message, status)


def status(store, owner, space):
    store.fetch(owner, space)
    with store.db() as c:
        r = c.execute("SELECT * FROM document_automation WHERE space=?", (space,)).fetchone()
        count = c.execute("SELECT count(*) FROM inbox_receipts WHERE space=?", (space,)).fetchone()[
            0
        ]
    return {
        "inbox": bool(r and r["inbox"]),
        "export": bool(r and r["export"]),
        "enabled": bool(r and r["enabled"]),
        "rules": json.loads(r["rules"]) if r else {},
        "last": json.loads(r["status"]) if r else {},
        "tracked": count,
    }


def configure(store, owner, space, body):
    store.fetch(owner, space)
    need(store, body.get("confirm") is True, "Confirmer les paramètres.")
    enabled = body.get("enabled")
    need(store, type(enabled) is bool, "Activation invalide.")
    rules = advanced.validate_rules(body.get("rules", {}))
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT inbox,export FROM document_automation WHERE space=?", (space,)
        ).fetchone()
        need(
            store,
            not enabled or (row and (row["inbox"] or row["export"])),
            "Dossier non autorisé par l’administrateur.",
        )
        c.execute(
            "INSERT INTO document_automation(space,enabled,rules) VALUES(?,?,?) ON CONFLICT(space) DO UPDATE SET enabled=excluded.enabled,rules=excluded.rules",
            (space, int(enabled), json.dumps(rules, ensure_ascii=False)),
        )
    return status(store, owner, space)


def root_for(kind):
    return os.environ.get("OPERIS_" + kind.upper() + "_ROOT", "")


def validate_folder(store, kind, name):
    if name is None:
        return
    need(
        store,
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", name)
        and name not in (".", ".."),
        "Nom de sous-dossier dédié invalide.",
    )
    root = root_for(kind)
    need(store, bool(root), "Montage dédié absent.")
    with safe_fd(root, name, True):
        pass


def grant(store, owner, space, inbox, export):
    store.fetch(owner, space)
    need(store, inbox or export, "Indiquer au moins un dossier.")
    validate_folder(store, "inbox", inbox)
    validate_folder(store, "export", export)
    roots = [root_for(k) for k in ("inbox", "export")]
    if all(roots) and all(os.path.isdir(p) for p in roots):
        need(store, not os.path.samefile(*roots), "Les deux montages doivent être distincts.")
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        # No reassignment of an already authorized path (receipt identity must remain stable).
        current = c.execute(
            "SELECT inbox,export FROM document_automation WHERE space=?", (space,)
        ).fetchone()
        for kind, name in (("inbox", inbox), ("export", export)):
            if name:
                need(
                    store,
                    not current or not current[kind] or current[kind] == name,
                    "Ne pas réattribuer une source existante ; créer un espace distinct.",
                    409,
                )
                need(
                    store,
                    not c.execute(
                        "SELECT 1 FROM document_automation WHERE " + kind + "=? AND space<>?",
                        (name, space),
                    ).fetchone(),
                    "Dossier déjà attribué à un autre espace.",
                    409,
                )
        c.execute(
            "INSERT INTO document_automation(space,inbox,export,enabled) VALUES(?,?,?,0) ON CONFLICT(space) DO UPDATE SET inbox=coalesce(excluded.inbox,inbox),export=coalesce(excluded.export,export),enabled=0",
            (space, inbox, export),
        )
    return status(store, owner, space)


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class Worker:
    def __init__(self, store, vault, interval=30, min_age=30):
        self.st = store
        self.vault = vault
        self.interval = interval
        self.min_age = min_age
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.seen = {}
        self.cursor = {}

    def start(self):
        self.thread = threading.Thread(target=self.loop, daemon=True, name="operis-automation")
        self.thread.start()

    def loop(self):
        while not self.stop.is_set():
            try:
                self.cycle()
            except Exception:
                # A global transient failure must not stop subsequent cycles.
                pass
            self.wake.wait(self.interval)
            self.wake.clear()

    def cycle(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            with self.st.db() as c:
                rows = [
                    dict(r)
                    for r in c.execute(
                        "SELECT a.*,s.owner FROM document_automation a JOIN spaces s ON s.id=a.space JOIN accounts u ON u.name=s.owner WHERE a.enabled=1 AND u.active=1"
                    )
                ]
            for row in rows:
                if self.stop.is_set():
                    break
                previous = json.loads(row["status"])
                result = {
                    "at": stamp(),
                    "imported": 0,
                    "duplicates": 0,
                    "waiting": 0,
                    "issues": [],
                    **{k: previous[k] for k in ("export", "export_documents") if k in previous},
                }
                try:
                    if row["inbox"]:
                        self.scan(row, result)
                except Exception:
                    result["issues"].append(
                        "Dossier d’arrivée inaccessible ou analyse interrompue."
                    )
                try:
                    if row["export"]:
                        self.export(row, result)
                except Exception:
                    result["issues"].append(
                        "Export interrompu, dossier indisponible ou limite atteinte."
                    )
                with self.st.db() as c:
                    c.execute(
                        "UPDATE document_automation SET status=? WHERE space=?",
                        (json.dumps(result, ensure_ascii=False), row["space"]),
                    )
        finally:
            self.lock.release()

    def scan(self, row, result):
        space, owner, folder = row["space"], row["owner"], row["inbox"]
        root = root_for("inbox")
        if not root:
            raise OSError("mount absent")
        with safe_fd(root, folder, True) as fd:
            # Work against one dedicated flat drop folder; never descend folders or follow links.
            names = []
            with os.scandir(fd) as entries:
                for entry in entries:
                    if len(names) >= 10000:
                        result["issues"].append(
                            "Dossier d’arrivée supérieur à 10 000 entrées : créer des lots plus petits. Aucun sous-ensemble arbitraire traité."
                        )
                        return
                    names.append(entry.name)
            names.sort()
        start = self.cursor.get(space, 0) % max(1, len(names))
        names = names[start:] + names[:start]
        scanned = 0
        attempts = 0
        deadline = time.monotonic() + 55
        for name in names:
            if attempts >= 5 or time.monotonic() > deadline or self.stop.is_set():
                break
            scanned += 1
            if (
                name.startswith(".")
                or name.endswith((".part", ".tmp", ".crdownload", "~"))
                or name.startswith("~$")
            ):
                continue
            if (
                len(name) > 180
                or any(ord(x) < 32 or ord(x) == 127 for x in name)
                or re.search(r"[\\/]", name)
            ):
                continue
            rel = folder + "/" + name
            cachekey = space + ":" + rel
            try:
                with safe_fd(root, rel) as fd:
                    before = os.fstat(fd)
                    signature = (
                        before.st_dev,
                        before.st_ino,
                        before.st_size,
                        before.st_mtime_ns,
                        before.st_ctime_ns,
                    )
                    if self.seen.get(cachekey) == signature:
                        continue
                    if time.time() - before.st_mtime < self.min_age:
                        result["waiting"] += 1
                        continue
                    if not 0 < before.st_size <= advanced.MAX_FILE:
                        result["issues"].append(name + " : vide ou supérieur à 8 Mio.")
                        self.seen[cachekey] = signature
                        continue
                    chunks = []
                    remaining = advanced.MAX_FILE + 1
                    while remaining:
                        chunk = os.read(fd, min(remaining, 65536))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        remaining -= len(chunk)
                    data = b"".join(chunks)
                    after = os.fstat(fd)
                    if (
                        after.st_dev,
                        after.st_ino,
                        after.st_size,
                        after.st_mtime_ns,
                        after.st_ctime_ns,
                    ) != signature or len(data) != before.st_size:
                        result["waiting"] += 1
                        continue
                if not self.st.upload_slots.acquire(blocking=False):
                    result["waiting"] += 1
                    break
                attempts += 1
                try:
                    state = self.st.fetch(owner, space)
                    title = Path(name).stem[:180] or name[:180]
                    outcome = self.st.upload(
                        owner,
                        space,
                        {
                            "rev": state["rev"],
                            "new": {"title": title},
                            "name": name,
                            "data": base64.b64encode(data).decode(),
                            "index": True,
                            "classify": True,
                            "auto_project": True,
                            "confirm": True,
                        },
                        self.vault,
                        source=rel,
                    )
                    result["duplicates" if outcome.get("duplicate") else "imported"] += 1
                    self.seen[cachekey] = signature
                finally:
                    self.st.upload_slots.release()
            except ConnectorError:
                continue  # directories, links, special files
            except Exception as e:
                # Preserve source and retry later; report conflicts without exposing stack or secrets.
                result["issues"].append(name + " : " + (getattr(e, "message", "dépôt à réessayer")))
            if len(result["issues"]) >= 12:
                break
        self.cursor[space] = (start + scanned) % max(1, len(names))
        if len(self.seen) > 20000:
            self.seen.clear()

    def export(self, row, result):
        space, owner, folder = row["space"], row["owner"], row["export"]
        state = self.st.fetch(owner, space)
        # Ignore mutations of tasks or preferences. Include project summaries and active document state/versions.
        selected = [
            r
            for r in state["records"]
            if r["kind"] in ("project", "document") and not r["archived"]
        ]
        digest = hashlib.sha256(
            json.dumps(selected, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        if digest == row["last_export"]:
            return
        root = root_for("export")
        if not root:
            raise OSError("mount absent")
        with safe_fd(root, folder, True) as fd:
            base = Path("/proc/self/fd") / str(fd)
            # Never overwrite existing exports; cap retained snapshots so automation cannot fill the volume unboundedly.
            with os.scandir(fd) as entries:
                count = sum(1 for entry in entries if entry.name.startswith("Consultation-"))
            if count >= 8:
                result["issues"].append(
                    "8 copies de consultation conservées. Libérer de la place manuellement."
                )
                return
            with self.st.db() as c:
                current = c.execute(
                    "SELECT export,enabled FROM document_automation WHERE space=?", (space,)
                ).fetchone()
                if not current or not current["enabled"] or current["export"] != folder:
                    return
            name = (
                "Consultation-"
                + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
                + "-"
                + digest[:8]
            )
            outcome = export_tree(
                self.st, owner, space, str(base / name), self.vault, expected_rev=state["rev"]
            )
            # New directory only, no deletion/overwrite of user documents. Path visible outside Operis.
            result["export"] = name
            result["export_documents"] = outcome["documents"]
            with self.st.db() as c:
                c.execute(
                    "UPDATE document_automation SET last_export=? WHERE space=?", (digest, space)
                )
