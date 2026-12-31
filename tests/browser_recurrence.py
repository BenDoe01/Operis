"""Chromium test of the recurrence audit and follow-up actions on fictitious data."""
import os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from server import Store, apply_change, new_state
import relational

with tempfile.TemporaryDirectory() as d:
    db = Path(d)/"test.sqlite3"
    store = Store(db)
    store.add_user("test-user","test-passphrase-long")
    space = store.list("test-user")[0]["id"]
    s=new_state()
    for due in ("2030-05-04","2030-05-03"):
        s=apply_change(s,{"action":"upsert","record":{"kind":"task","title":"Fictitious series","due":due,"repeat":"daily","status":"todo"}})
    a,b=s["records"]
    for r in (a,b):
        r.pop("series_id");r.pop("occurrence_date")
    a.update(status="done",series_next=b["id"])
    s=apply_change(s,{"action":"upsert","record":{"kind":"task","title":"Fictitious reply","status":"waiting","followup":"2025-01-01","followup_policy":"allowed"}})
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        relational.write_state(c,space,s)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
    proc=subprocess.Popen([sys.executable,"server.py","--db",str(db),"serve","--port",str(port)],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f"http://127.0.0.1:{port}"
        for _ in range(100):
            try: urllib.request.urlopen(base+"/health",timeout=1).close();break
            except OSError: time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None,headless=True,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":390,"height":800})
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto(base)
            page.get_by_label("Identifiant").fill("test-user")
            page.get_by_label("Mot de passe").fill("test-passphrase-long")
            page.get_by_role("button",name="Se connecter").click()
            page.get_by_role("heading",name="Aujourd’hui").wait_for()
            page.locator(".nav").get_by_role("button",name="Tâches",exact=True).click()
            page.get_by_role("heading",name="Séries à vérifier").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+2")
            page.once("dialog",lambda dialog: dialog.accept())
            page.get_by_role("button",name="Arrêter la série",exact=True).first.click()
            page.get_by_text("Série arrêtée",exact=False).first.wait_for()
            page.once("dialog",lambda dialog: dialog.accept())
            page.get_by_role("button",name="Relance effectuée").click()
            page.get_by_role("button",name="Relance effectuée").wait_for(state="hidden")
            page.locator(".nav").get_by_role("button",name="Journal",exact=True).click()
            page.get_by_text("Relance enregistrée · Fictitious reply").wait_for()
            assert not errors,errors
            browser.close()
        final=store.fetch("test-user",space)
        assert len(final["records"])==3
        assert final["records"][1]["repeat"]=="none"
        assert final["records"][2]["status"]=="waiting" and not final["records"][2]["followup"]
        print("Chromium: anomaly, stop series, follow-up, journal, mobile width and data preservation OK")
    finally:
        proc.terminate();proc.wait(timeout=10)
