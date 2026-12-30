import os, sys, io, json, base64, zipfile, tempfile, unittest, threading, urllib.request, urllib.error, http.cookiejar, hashlib, time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Handler, ThreadingHTTPServer, Problem
from connectors import Integrations
from automation import Worker, grant, configure, status
import advanced


class AccountsAndAutomation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.st = Store(self.root / "db.sqlite3")
        self.st.add_user("admin", "test-administrator-2027", "admin")
        self.st.add_user("alice", "test-user-password-2027")
        self.st.add_user("bob", "test-user-password-2027")
        self.it = Integrations(self.st, env={})
        self.sid = self.st.list("alice")[0]["id"]
        self.bob = self.st.list("bob")[0]["id"]
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.srv.store = self.st
        self.srv.integrations = self.it
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:" + str(self.srv.server_port)
        self.env = patch.dict(
            os.environ,
            {
                "OPERIS_INBOX_ROOT": str(self.root / "in"),
                "OPERIS_EXPORT_ROOT": str(self.root / "out"),
            },
        )
        self.env.start()
        self.inbox = self.root / "in" / "alice"
        self.export = self.root / "out" / "alice"
        self.inbox.mkdir(parents=True)
        self.export.mkdir(parents=True)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.env.stop()
        self.tmp.cleanup()

    def req(self, path, body=None, user=None, opener=None, expect=200):
        h = {}
        if user:
            h["Authorization"] = (
                "Basic "
                + base64.b64encode(
                    (
                        user
                        + ":"
                        + (
                            "test-administrator-2027"
                            if user == "admin"
                            else "test-user-password-2027"
                        )
                    ).encode()
                ).decode()
            )
        if body is not None:
            h.update({"X-Operis-Request": "1", "Content-Type": "application/json"})
        r = urllib.request.Request(
            self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=h
        )
        try:
            with (opener or urllib.request.build_opener()).open(r, timeout=10) as res:
                self.assertEqual(res.status, expect)
                b = res.read()
                return json.loads(b) if res.headers.get_content_type() == "application/json" else b
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, expect, e.read())

    def test_language_api(self):
        self.req("/api/language", {"language": "en"}, expect=401)
        self.req("/api/language", {"language": "es"}, user="alice", expect=400)
        self.req("/api/language", {"language": "en", "owner": "bob"}, user="alice", expect=400)
        self.assertEqual(
            self.req("/api/language", {"language": "en"}, user="alice"), {"language": "en"}
        )
        self.assertEqual(self.req("/api/spaces", user="alice")["language"], "en")
        self.assertEqual(self.req("/api/spaces", user="bob")["language"], "fr")

    def test_login_admin_and_session_revocation(self):
        self.assertIn(b"login-form", self.req("/"))
        self.req("/api/admin", user="alice", expect=403)
        self.req("/api/admin", user="admin")
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        self.req(
            "/api/login", {"name": "alice", "password": "test-user-password-2027"}, opener=opener
        )
        self.assertEqual(self.req("/api/spaces", opener=opener)["role"], "user")
        self.assertEqual(len(list(jar)), 1)
        self.req("/api/admin", opener=opener, expect=403)
        self.req(
            "/api/admin",
            {
                "action": "grant-ai",
                "name": "alice",
                "space": self.sid,
                "provider": "mistral",
                "model": "test-model",
                "calls": 3,
                "confirm": True,
            },
            user="admin",
        )
        self.assertTrue(self.it.get(self.sid, "mistral")["enabled"])
        self.req(
            "/api/admin",
            {
                "action": "revoke-ai",
                "name": "alice",
                "space": self.sid,
                "provider": "mistral",
                "confirm": True,
            },
            user="alice",
            expect=403,
        )
        self.req(
            "/api/admin",
            {
                "action": "revoke-ai",
                "name": "alice",
                "space": self.sid,
                "provider": "mistral",
                "confirm": True,
            },
            user="admin",
        )
        self.assertFalse(self.it.get(self.sid, "mistral").get("enabled"))
        self.it.env["OPERIS_NAS_ROOT"] = str(self.root / "in")
        self.req(
            "/api/admin",
            {
                "action": "grant-nas",
                "name": "alice",
                "space": self.sid,
                "relative": "alice",
                "source": "test-source",
                "brand": "synology",
                "transport": "local",
                "confirm": True,
            },
            user="admin",
        )
        self.assertTrue(self.it.get(self.sid, "nas")["granted"])
        self.req(
            "/api/admin",
            {"action": "revoke-nas", "name": "alice", "space": self.sid, "confirm": True},
            user="admin",
        )
        self.assertFalse(self.it.get(self.sid, "nas").get("granted"))
        self.req("/api/spaces/" + self.bob, opener=opener, expect=404)
        self.req(
            "/api/admin",
            {
                "action": "create",
                "name": "charlie",
                "password": "another-strong-password",
                "role": "user",
                "confirm": True,
            },
            user="admin",
        )
        self.req(
            "/api/admin",
            {"action": "active", "name": "alice", "active": False, "confirm": True},
            user="admin",
        )
        self.req("/api/spaces", opener=opener, expect=401)
        self.req("/api/spaces", user="alice", expect=401)
        self.req(
            "/api/admin",
            {"action": "active", "name": "admin", "active": False, "confirm": True},
            user="admin",
            expect=400,
        )
        self.req(
            "/api/admin",
            {"action": "active", "name": "alice", "active": True, "confirm": True},
            user="admin",
        )
        self.req(
            "/api/login", {"name": "alice", "password": "test-user-password-2027"}, opener=opener
        )
        self.req("/api/logout", {}, opener=opener)
        self.req("/api/spaces", opener=opener, expect=401)
        self.req(
            "/api/login", {"name": "alice", "password": "test-user-password-2027"}, opener=opener
        )
        self.req(
            "/api/password",
            {"old": "test-user-password-2027", "password": "new-strong-user-password"},
            opener=opener,
        )
        self.req("/api/spaces", opener=opener, expect=401)
        self.req("/api/spaces", user="alice", expect=401)

    def test_automation_source_isolation_versions_export_and_resume(self):
        a = self.sid
        self.req("/api/spaces/" + a + "/automation", user="bob", expect=404)
        self.req(
            "/api/spaces/" + a + "/automation",
            {"enabled": True, "rules": {}, "confirm": True},
            user="alice",
            expect=400,
        )
        self.req(
            "/api/admin",
            {
                "action": "grant-automation",
                "name": "alice",
                "space": a,
                "inbox": "alice",
                "export": "alice",
                "confirm": True,
            },
            user="admin",
            expect=400,
        )
        self.req(
            "/api/admin",
            {
                "action": "grant-automation",
                "name": "alice",
                "space": a,
                "inbox": "alice",
                "export": "alice",
                "confirm": True,
                "confirm_plaintext": True,
            },
            user="admin",
        )
        with self.assertRaises(Problem):
            grant(self.st, "bob", self.bob, "alice", None)
        s = self.st.mutate(
            "alice",
            a,
            {
                "rev": 0,
                "action": "upsert",
                "record": {
                    "kind": "project",
                    "title": "Jardins fictifs",
                    "activity": "Jardins",
                    "document_aliases": "concertation jardins; jardinage 2027",
                },
            },
        )
        p = s["records"][0]["id"]
        self.req(
            "/api/spaces/" + a + "/automation",
            {"enabled": True, "rules": {"Ateliers": ["questionnaire"]}, "confirm": True},
            user="alice",
        )
        f = self.inbox / "concertation jardins questionnaire.txt"
        f.write_text("Information fictive alpha")
        outside = self.root / "secret.txt"
        outside.write_text("secret extérieur")
        (self.inbox / "link.txt").symlink_to(outside)
        (self.inbox / "sub").mkdir()
        (self.inbox / "sub" / "not.txt").write_text("no")
        w = Worker(self.st, self.it.vault, min_age=0)
        w.cycle()
        s = self.st.fetch("alice", a)
        docs = [r for r in s["records"] if r["kind"] == "document"]
        self.assertEqual(len(docs), 1)
        r = docs[0]
        self.assertEqual(r["category"], "Ateliers")
        self.assertEqual(r["project"], p)
        self.assertEqual(f.read_text(), "Information fictive alpha")
        self.assertEqual(len(list(self.export.glob("Consultation-*"))), 1)
        snap = next(self.export.glob("Consultation-*"))
        self.assertTrue((snap / "Inventaire.csv").exists())
        self.assertEqual(len(list(snap.glob("*/*/*/*.txt"))), 1)
        self.assertFalse((snap / ".INCOMPLETE").exists())
        # Restart, same file: no duplicate and no repeat export.
        Worker(self.st, self.it.vault, min_age=0).cycle()
        self.assertEqual(len(self.st.doc_versions("alice", a, r["id"])), 1)
        self.assertEqual(len(list(self.export.glob("Consultation-*"))), 1)
        f.write_text("Information fictive beta")
        w.cycle()
        self.assertEqual(len(self.st.doc_versions("alice", a, r["id"])), 2)
        self.assertEqual(len(list(self.export.glob("Consultation-*"))), 2)
        # A human restores old version; further edits to source must not overwrite it.
        s = self.st.fetch("alice", a)
        self.st.doc_restore_version(
            "alice",
            a,
            {"record": r["id"], "rev": s["rev"], "version": 1, "confirm": True},
            self.it.vault,
        )
        f.write_text("Information fictive gamma")
        w.cycle()
        self.assertEqual(len(self.st.doc_versions("alice", a, r["id"])), 3)
        self.assertTrue(any("Conflit" in x for x in status(self.st, "alice", a)["last"]["issues"]))
        configure(self.st, "alice", a, {"enabled": False, "rules": {}, "confirm": True})
        (self.inbox / "new.txt").write_text("no")
        w.cycle()
        self.assertEqual(
            len([r for r in self.st.fetch("alice", a)["records"] if r["kind"] == "document"]), 1
        )

    def test_office_and_custom_classification(self):
        def archive(parts):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for k, v in parts.items():
                    z.writestr(k, v)
            return b.getvalue()

        x = archive(
            {
                "xl/sharedStrings.xml": '<sst xmlns="urn:x"><si><t>Jardin collectif</t></si></sst>',
                "xl/worksheets/sheet1.xml": '<worksheet xmlns="urn:x"><c t="s"><v>0</v></c><c t="inlineStr"><is><t>Refacturation</t></is></c><c><v>42</v></c></worksheet>',
            }
        )
        text, result = advanced.extract("a.xlsx", x)
        self.assertIn("Jardin collectif", text)
        self.assertIn("Refacturation", text)
        self.assertIn("42", text)
        text, result = advanced.extract(
            "a.pptx",
            archive({"ppt/slides/slide1.xml": '<s xmlns="urn:x"><t>Concertation fictive</t></s>'}),
        )
        self.assertIn("Concertation fictive", text)
        text, result = advanced.extract(
            "bad.xlsx",
            archive({"xl/worksheets/sheet1.xml": '<!DOCTYPE a [<!ENTITY x "no">]><a>&x;</a>'}),
        )
        self.assertEqual(text, "")
        self.assertEqual(
            advanced.classify("facture", "facture.txt", "", {"Budget": ["facture"]})[0], "Budget"
        )
        self.assertEqual(
            advanced.suggest_project(
                [
                    {"kind": "project", "id": "a", "archived": False, "title": "Jardins 2027"},
                    {"kind": "project", "id": "b", "archived": False, "title": "Jardins 2027"},
                ],
                "Jardins 2027",
                "a.txt",
            ),
            "",
        )

    def test_scanned_pdf_ocr(self):
        import shutil

        if not all(shutil.which(x) for x in ("pdftoppm", "pdftotext", "tesseract")):
            self.skipTest("OCR tools unavailable")
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            self.skipTest("fixture requires Pillow")
        im = Image.new("RGB", (1100, 300), "white")
        draw = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 64)
        except OSError:
            self.skipTest("fixture font unavailable")
        draw.text((40, 80), "GARDEN PROJECT 2027", font=font, fill="black")
        buf = io.BytesIO()
        im.save(buf, format="PDF")
        text, result = advanced.extract("scan.pdf", buf.getvalue())
        self.assertIn("GARDEN", text.upper(), result)
        self.assertIn("OCR PDF", result)


if __name__ == "__main__":
    unittest.main()
