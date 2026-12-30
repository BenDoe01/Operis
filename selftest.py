"""Offline smoke test. Never read or write the configured production volumes."""

import base64, json, os, shutil, subprocess, sys, tempfile, threading, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from server import Store, Handler, BoundedHTTPServer, atomic_backup, verify_backup
from connectors import Integrations
from version import VERSION


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def main():
    ZoneInfo("Europe/Paris")
    for tool in ("tesseract", "pdftotext", "pdftoppm"):
        check(shutil.which(tool), tool)
    languages = subprocess.check_output(
        ["tesseract", "--list-langs"], text=True, timeout=10
    ).splitlines()
    if "--image" in sys.argv:
        check({"fra", "eng"} <= set(languages), "OCR FR/EN")
        check(os.getuid() == 10001, "UID")
    check(
        all(
            (Path(__file__).parent / "web" / s).is_file()
            for s in (
                "app.js",
                "i18n.js",
                "index.html",
                "login.html",
                "login.js",
                "planner.js",
                "style.css",
            )
        ),
        "interface",
    )
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        store = Store(root / "sample.sqlite3")
        store.add_user("demo", "local-instance-check", "admin")
        it = Integrations(store, env={})
        space = store.list("demo")[0]["id"]
        check(store.language("demo") == "fr", "fr")
        store.set_language("demo", "en")
        result = store.upload(
            "demo",
            space,
            {
                "rev": 0,
                "new": {"title": "Invoice"},
                "name": "invoice.txt",
                "data": base64.b64encode(b"example").decode(),
                "index": True,
                "classify": True,
                "confirm": True,
            },
            it.vault,
        )
        check(result["records"][0]["category"] == "Finances", "classification")
        atomic_backup(store, root / "backup.sqlite3")
        check(verify_backup(root / "backup.sqlite3", it.vault.path)["versions"] == 1, "backup")
        with BoundedHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.store = store
            server.integrations = it
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with local.open(
                    "http://127.0.0.1:%s/health" % server.server_port, timeout=4
                ) as res:
                    check(json.load(res)["version"] == VERSION, "HTTP")
            finally:
                server.shutdown()
                thread.join(5)
    print(
        "Operis",
        VERSION,
        "OK — HTTP, espaces, langues, GED, sauvegarde / HTTP, workspaces, languages, documents, backup",
    )


if __name__ == "__main__":
    main()
