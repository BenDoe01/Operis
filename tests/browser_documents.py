"""Real Chromium browser smoke test; all data fictitious."""

import tempfile, subprocess, sys, time, urllib.request, os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    db = str(Path(d) / "test.sqlite3")
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from server import Store; import sys; s=Store(sys.argv[1]); s.add_user('admin','test-admin-passphrase-2027','admin'); s.add_user('utilisateur','test-user-passphrase-2027')",
            db,
        ],
        cwd=ROOT,
        check=True,
    )
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--db", db, "serve", "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for i in range(100):
            try:
                urllib.request.urlopen(base + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("CHROMIUM") or None, headless=True, args=["--no-sandbox"]
            )
            page = browser.new_page(viewport={"width": 1440, "height": 920})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base)
            page.get_by_label("Identifiant").fill("admin")
            page.get_by_label("Mot de passe").fill("test-admin-passphrase-2027")
            page.get_by_role("button", name="Se connecter").click()
            page.get_by_role("heading", name="Aujourd’hui").wait_for()
            page.get_by_role("button", name="Administration", exact=True).click()
            page.get_by_role("heading", name="Comptes et configurations").wait_for(state="hidden")
            page.get_by_role("heading", name="Comptes", exact=True).wait_for()
            assert page.get_by_text("utilisateur", exact=True).count() > 0
            page.get_by_role("button", name="Déconnexion").click()
            page.get_by_role("heading", name="Connexion").wait_for()
            page.get_by_label("Identifiant").fill("utilisateur")
            page.get_by_label("Mot de passe").fill("test-user-passphrase-2027")
            page.get_by_role("button", name="Se connecter").click()
            page.get_by_role("heading", name="Aujourd’hui").wait_for()
            assert page.get_by_role("button", name="Administration", exact=True).count() == 0
            page.get_by_role("button", name="Projets", exact=True).click()
            page.get_by_role("button", name="+ Nouveau projet").click()
            page.locator("#edit-form input[name=title]").fill("Jardins fictifs")
            page.locator("#edit-form input[name=activity]").fill("Jardins")
            page.locator("#edit-form input[name=document_aliases]").fill("concertation jardins")
            page.locator("#save-editor").click()
            page.get_by_role("button", name="Jardins fictifs", exact=False).wait_for()
            page.get_by_role("button", name="Documents", exact=True).click()
            page.get_by_role("button", name="+ Document").click()
            page.locator("#edit-form input[name=title]").fill("Compte rendu concertation jardins")
            page.locator("#new-managed-file").set_input_files(
                {
                    "name": "compte rendu concertation jardins.txt",
                    "mimeType": "text/plain",
                    "buffer": b"Information fictive 2027",
                }
            )
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#save-editor").click()
            page.get_by_role(
                "button", name="Compte rendu concertation jardins", exact=False
            ).wait_for()
            page.get_by_role("button", name="Cartes", exact=True).click()
            page.locator(".document-tile").wait_for()
            assert "Jardins fictifs" in page.locator(".document-tile").inner_text()
            page.get_by_role("button", name="À classer", exact=False).click()
            page.get_by_text("Aucune pièce correspondant aux filtres.").wait_for()
            page.get_by_role("button", name="Tous", exact=False).click()
            page.locator(".document-tile").wait_for()
            page.get_by_role("button", name="Automatisation", exact=True).click()
            page.get_by_role("heading", name="Automatisation documentaire").wait_for()
            page.locator("#automation-form textarea").fill("Ateliers = questionnaire ; atelier")
            page.locator("#automation-form button[type=submit]").click()
            page.get_by_text("Paramètres enregistrés.").wait_for()
            page.get_by_role("button", name="Fermer", exact=True).click()
            page.get_by_role("button", name="Importer plusieurs fichiers").click()
            page.locator("#doc-batch-form input[type=file]").set_input_files(
                [
                    {"name": "dossier-a.txt", "mimeType": "text/plain", "buffer": b"Fictif A"},
                    {"name": "dossier-b.txt", "mimeType": "text/plain", "buffer": b"Fictif B"},
                ]
            )
            page.once("dialog", lambda d: d.accept())
            page.get_by_role("button", name="Démarrer le dépôt").click()
            page.locator("#batch-progress").get_by_text("2 déposé(s)", exact=False).wait_for()
            page.get_by_role("button", name="Fermer", exact=True).click()
            # Real responsive check, no horizontal overflow.
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(300)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+2"), (
                "mobile overflow"
            )
            assert not errors, errors
            if os.getenv("OPERIS_SCREENSHOT"):
                page.screenshot(path=os.environ["OPERIS_SCREENSHOT"], full_page=True)
            browser.close()
            print(
                "PASS Chromium : connexion, rôle admin, comptes, déconnexion, projet/alias, dépôt, affectation, cartes, filtres, règles, mobile, absence d’erreurs JS."
            )
    finally:
        proc.terminate()
        proc.wait(timeout=10)
