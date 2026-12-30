"""Real Chromium smoke test: no horizontal page overflow across representative widths."""
import os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    db = str(Path(d)/"test.sqlite3")
    subprocess.run([sys.executable,"-c","from server import Store; import sys; Store(sys.argv[1]).add_user('test-admin','test-password-very-long','admin')", db],cwd=ROOT,check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
    server = subprocess.Popen([sys.executable,"server.py","--db",db,"serve","--port",str(port)],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base+"/health",timeout=1).close(); break
            except OSError: time.sleep(.1)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None,headless=True,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":920})
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto(base)
            page.get_by_label("Identifiant").fill("test-admin")
            page.get_by_label("Mot de passe").fill("test-password-very-long")
            page.get_by_role("button",name="Se connecter").click()
            page.get_by_role("heading",name="Aujourd’hui").wait_for()
            for width in (320,390,768,1024,1440,1920):
                page.set_viewport_size({"width":width,"height":900})
                for label in ("Aujourd’hui","Projets","Tâches","Agenda","Documents","Paramètres","Administration"):
                    page.locator(".nav").get_by_role("button",name=label,exact=False).first.click()
                    page.wait_for_timeout(120)
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+2"), (width,label,page.evaluate("document.documentElement.scrollWidth"))
                page.locator(".nav").get_by_role("button",name="Agenda",exact=True).click()
                page.get_by_role("button",name="+ Rendez-vous").click()
                assert page.locator("#editor").evaluate("(e)=>e.getBoundingClientRect().width <= innerWidth"),width
                page.locator("#cancel-editor").click()
            assert not errors,errors
            browser.close()
        print("Responsive : 6 largeurs, 7 vues et formulaire agenda OK.")
    finally:
        server.terminate(); server.wait(timeout=10)
