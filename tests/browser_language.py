"""Bilingual UI and account isolation on real, local Chromium."""

import os, socket, sys, tempfile, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import Store


def must_fit(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+2"), (
        page.locator("h1").first.inner_text()
    )


def run(base):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None, headless=True)
        ctx = browser.new_context(viewport={"width": 1360, "height": 920}, locale="en-GB")
        errors = []
        page = ctx.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def await_page(name):
            page.get_by_role("heading", name=name, exact=True, level=1).wait_for()

        def login(user):
            page.locator("#login-form input[name=name]").fill(user)
            page.locator("#login-form input[name=password]").fill("fake-passphrase-" + user)
            page.locator("#login-form button").click()

        page.goto(base)
        assert page.locator("html").get_attribute("lang") == "fr"
        page.locator("#login-language").select_option("en")
        page.get_by_label("Username").fill("admin")
        page.get_by_label("Password").fill("invalid")
        click("Sign in")
        page.get_by_text("Incorrect username or password.", exact=True).wait_for()
        login("admin")
        await_page("Aujourd’hui")
        click("Paramètres")
        page.locator("input[name=margin]").fill("34")
        page.locator("select[name=language]").select_option("en")
        click("Utiliser cette langue")
        await_page("Settings")
        assert page.locator("input[name=margin]").input_value() == "34"
        assert page.locator("html").get_attribute("lang") == "en"
        assert page.locator("select[name=language]").evaluate("s => s===document.activeElement")
        click("Projects")
        click("+ New project")
        page.locator("#edit-form input[name=title]").fill("Aujourd’hui")
        page.locator("#edit-form textarea[name=body]").fill("Réception")
        click("Save")
        page.get_by_text("Aujourd’hui", exact=True).first.wait_for()
        page.reload()
        await_page("Today")
        page.set_viewport_size({"width": 390, "height": 844})
        for view in (
            "Inbox",
            "Projects",
            "Tasks",
            "Calendar",
            "Documents",
            "Notes & decisions",
            "Contacts",
            "Activity log",
            "Settings",
            "Administration",
        ):
            page.locator("button[data-view]").filter(has_text=view).first.click()
            if view == "Administration":
                page.get_by_role("heading", name="Accounts", exact=True).wait_for()
            if view == "Documents":
                click("Upload multiple files")
                page.get_by_text("Files to upload", exact=True).wait_for()
                must_fit(page)
                click("Close")
                click("Automation")
                page.locator("#automation-form").wait_for()
                must_fit(page)
            if os.getenv("SHOW_TEXT"):
                print(view, page.locator("main").inner_text()[:1700], flush=True)
            must_fit(page)
        click("Projects")
        page.get_by_text("Aujourd’hui", exact=True).first.wait_for()
        page.set_viewport_size({"width": 1360, "height": 920})
        click("Sign out")
        page.get_by_role("heading", name="Sign in").wait_for()
        login("bob")
        await_page("Aujourd’hui")
        assert page.locator("html").get_attribute("lang") == "fr"
        click("Déconnexion")
        page.get_by_role("heading", name="Connexion").wait_for()
        page.evaluate("localStorage.clear()")
        login("admin")
        await_page("Today")
        click("Settings")
        page.locator("select[name=language]").select_option("fr")
        click("Apply language")
        await_page("Paramètres")
        page.reload()
        await_page("Aujourd’hui")
        assert not errors, errors
        browser.close()
        print(
            "PASS Chromium: FR default, login errors, EN persistence, mobile navigation, settings draft, protected project title, account isolation, FR reset."
        )


with tempfile.TemporaryDirectory() as d:
    db = str(Path(d) / "test.sqlite3")
    st = Store(db)
    for name in ("admin", "bob"):
        st.add_user(name, "fake-passphrase-" + name, "admin" if name == "admin" else "user")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--db", db, "serve", "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for i in range(100):
            try:
                urllib.request.urlopen(base + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        run(base)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
