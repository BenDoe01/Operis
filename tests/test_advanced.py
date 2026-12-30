import base64, json, os, shutil, subprocess, sys, tempfile, unittest, threading, urllib.request, urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Handler, ThreadingHTTPServer
import advanced
from connectors import Integrations


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "test.sqlite3"
        self.st = Store(self.db)
        self.st.add_user("alice", "fictional-password-alpha")
        self.st.add_user("bob", "fictional-password-bravo")
        self.it = Integrations(self.st, env={})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.srv.store = self.st
        self.srv.integrations = self.it
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:" + str(self.srv.server_address[1])
        self.sid = self.st.list("alice")[0]["id"]
        self.path = "/api/spaces/" + self.sid

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, path, body=None, expect=200, user="alice", raw=False):
        pw = {"alice": "fictional-password-alpha", "bob": "fictional-password-bravo"}[user]
        h = {"Authorization": "Basic " + base64.b64encode((user + ":" + pw).encode()).decode()}
        if body is not None:
            h.update({"Content-Type": "application/json", "X-Operis-Request": "1"})
        r = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=h,
        )
        try:
            with urllib.request.urlopen(r, timeout=20) as res:
                self.assertEqual(res.status, expect)
                data = res.read()
                return data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, expect, e.read())

    def add(self, rev, record):
        return self.req(self.path + "/mutate", {"rev": rev, "action": "upsert", "record": record})

    def test_document_versions_search_isolation_and_restore(self):
        s = self.add(
            0,
            {
                "kind": "document",
                "title": "Pièce fictive",
                "check": "expected",
                "category": "Courriers",
                "tags": "essai",
            },
        )
        rid = s["records"][0]["id"]
        path = self.path + "/upload"
        data = {
            "rev": 1,
            "record": rid,
            "name": "test.txt",
            "data": base64.b64encode("Étude confidentielle fictive".encode()).decode(),
            "index": True,
            "confirm": True,
        }
        self.req(path, data, 404, "bob")
        s = self.req(path, data)
        self.assertEqual(s["rev"], 2)
        self.assertEqual(s["records"][0]["location"], "operis:local")
        self.req(path, data, 409)
        same = self.req(path, {**data, "rev": 2})
        self.assertTrue(same["duplicate"])
        found = self.req(self.path + "/document-search", {"query": "etude confidentielle"})
        self.assertEqual(found["results"][0]["id"], rid)
        self.assertIn("Étude", self.req(self.path + "/documents/" + rid + "/1/text")["text"])
        self.req(self.path + "/documents/" + rid + "/1/text", expect=404, user="bob")
        self.req(self.path + "/document-search", {"query": "etude"}, 404, "bob")
        self.assertEqual(
            self.req(self.path + "/documents/" + rid + "/1", raw=True),
            "Étude confidentielle fictive".encode(),
        )
        self.req(self.path + "/documents/" + rid + "/1", expect=404, user="bob")
        s = self.req(
            path,
            {
                **data,
                "rev": 2,
                "name": "test2.txt",
                "data": base64.b64encode(b"Version seconde").decode(),
            },
        )
        self.assertEqual(len(self.req(self.path + "/documents/" + rid)), 2)
        self.assertEqual(
            self.req(self.path + "/document-search", {"query": "etude"})["results"], []
        )
        self.assertNotIn("confidentielle".encode(), self.db.read_bytes())
        # Portable JSON has no content: imported managed record becomes expected.
        imported = self.req(
            "/api/import",
            {
                "format": "operis-1",
                "name": "Copie",
                "records": s["records"],
                "journal": s["journal"],
                "prefs": s["prefs"],
            },
            201,
        )
        restored = self.req("/api/spaces/" + imported["id"])
        self.assertEqual(restored["records"][0]["check"], "expected")
        # Full backup + old key in separate test directory.
        dest = Path(self.tmp.name) / "restored.sqlite3"
        root = Path(__file__).resolve().parents[1]
        subprocess.run(
            [sys.executable, str(root / "server.py"), "--db", str(self.db), "backup", str(dest)],
            check=True,
            capture_output=True,
        )
        dstore = Store(dest)
        from vault import VaultError

        with self.assertRaises(VaultError):
            Integrations(dstore, env={})
        shutil.copyfile(str(self.db) + ".vault.key", str(dest) + ".vault.key")
        os.chmod(str(dest) + ".vault.key", 0o600)
        d_it = Integrations(dstore, env={})
        self.assertEqual(
            dstore.doc_download("alice", self.sid, rid, 2, d_it.vault)[0], b"Version seconde"
        )
        subprocess.run(
            [sys.executable, str(root / "server.py"), "--db", str(dest), "check-db"],
            check=True,
            capture_output=True,
        )

    def test_direct_deposit_restore_and_quota(self):
        p = self.path + "/upload"
        data = {
            "rev": 0,
            "new": {
                "title": "Compte rendu",
                "project": "",
                "category": "Dossier fictif",
                "tags": "Assemblée",
            },
            "name": "archive.txt",
            "data": base64.b64encode(b"Premiere version").decode(),
            "index": True,
            "confirm": True,
        }
        s = self.req(p, data)
        rid = s["records"][0]["id"]
        self.assertEqual(s["rev"], 1)
        self.assertEqual(
            self.req(self.path + "/document-search", {"query": "assemblee"})["results"][0]["id"],
            rid,
        )
        second = {
            "rev": 1,
            "record": rid,
            "name": "v2.txt",
            "data": base64.b64encode(b"Deuxieme version").decode(),
            "index": True,
            "confirm": True,
        }
        s = self.req(p, second)
        self.assertEqual(s["rev"], 2)
        restore = {"rev": 2, "record": rid, "version": 1, "confirm": True}
        self.req(self.path + "/document-restore", restore, 404, "bob")
        self.req(self.path + "/document-restore", {**restore, "confirm": False}, 400)
        s = self.req(self.path + "/document-restore", restore)
        self.assertEqual(s["rev"], 3)
        self.assertEqual(
            self.req(self.path + "/documents/" + rid + "/3", raw=True), b"Premiere version"
        )
        self.assertEqual(
            self.req(self.path + "/documents/" + rid + "/2", raw=True), b"Deuxieme version"
        )
        self.assertTrue(
            self.req(self.path + "/document-restore", {**restore, "rev": 3})["duplicate"]
        )
        usage = self.req(self.path + "/document-usage")
        self.assertEqual(usage["versions"], 3)
        self.assertEqual(usage["managed"], 1)
        self.req(self.path + "/document-usage", expect=404, user="bob")
        self.assertEqual(
            len(self.req(self.path + "/document-search", {"query": "premiere"})["results"]), 1
        )
        self.assertEqual(
            self.req(self.path + "/document-search", {"query": "deuxieme"})["results"], []
        )
        r = s["records"][0]
        self.req(
            self.path + "/mutate",
            {"rev": 3, "action": "upsert", "record": {**r, "check": "expected"}},
            409,
        )

    def test_large_document_and_backup_verification(self):
        import hashlib

        data = b"x" * (5 * 1024 * 1024)
        s = self.req(
            self.path + "/upload",
            {
                "rev": 0,
                "new": {"title": "Fichier plus volumineux"},
                "name": "grand.bin",
                "data": base64.b64encode(data).decode(),
                "confirm": True,
            },
        )
        rid = s["records"][0]["id"]
        self.assertEqual(
            hashlib.sha256(self.req(self.path + "/documents/" + rid + "/1", raw=True)).digest(),
            hashlib.sha256(data).digest(),
        )
        root = Path(__file__).resolve().parents[1]
        dest = Path(self.tmp.name) / "snapshot.sqlite3"
        key = Path(str(self.db) + ".vault.key")
        cmd = [sys.executable, str(root / "server.py")]
        subprocess.run(
            cmd + ["--db", str(self.db), "backup", str(dest)], check=True, capture_output=True
        )
        before = hashlib.sha256(dest.read_bytes()).digest()
        result = subprocess.run(
            cmd + ["verify-backup", str(dest), str(key)], check=True, capture_output=True, text=True
        )
        self.assertEqual(json.loads(result.stdout)["versions"], 1)
        self.assertTrue(json.loads(result.stdout)["key_confirmed"])
        wrong = Path(self.tmp.name) / "wrong.key"
        wrong.write_bytes(os.urandom(32))
        os.chmod(wrong, 0o600)
        self.assertNotEqual(
            subprocess.run(
                cmd + ["verify-backup", str(dest), str(wrong)], capture_output=True
            ).returncode,
            0,
        )
        self.assertNotEqual(
            subprocess.run(
                cmd + ["verify-backup", str(dest), str(wrong) + "absent"], capture_output=True
            ).returncode,
            0,
        )
        self.assertEqual(hashlib.sha256(dest.read_bytes()).digest(), before)
        self.assertFalse(Path(str(wrong) + "absent").exists())
        self.assertNotEqual(
            subprocess.run(
                cmd + ["--db", str(self.db), "backup", str(dest)], capture_output=True
            ).returncode,
            0,
        )
        self.assertEqual(hashlib.sha256(dest.read_bytes()).digest(), before)

    def test_automatic_classification_and_external_tree(self):
        p = self.path + "/upload"
        state = self.add(
            0, {"kind": "project", "title": "Concertation", "activity": "Jardins fictifs"}
        )
        project = state["records"][0]["id"]
        data = {
            "rev": 1,
            "new": {"title": "Compte rendu", "project": project},
            "name": "compte rendu.txt",
            "data": base64.b64encode(b"Decision fictive").decode(),
            "confirm": True,
        }
        s = self.req(p, data)
        doc = s["records"][-1]
        rid = doc["id"]
        self.assertEqual(doc["category"], "Comptes rendus")
        self.assertIn("automatique", doc["classification"])
        self.assertEqual(
            self.req(self.path + "/document-search", {"query": "decision fictive"})["results"][0][
                "id"
            ],
            rid,
        )
        s = self.add(
            2,
            {
                "kind": "document",
                "title": "Fiche attendue",
                "project": project,
                "check": "expected",
            },
        )
        s = self.add(
            3,
            {
                "kind": "document",
                "title": "Document référencé",
                "project": project,
                "location": "https://example.test/fiche",
                "check": "verified",
                "category": "Courriers",
            },
        )
        s = self.req(
            p,
            {
                "rev": 4,
                "new": {"title": "Document ambigu", "project": project},
                "name": "facture convention.txt",
                "data": "dGVzdA==",
                "confirm": True,
                "index": False,
            },
        )
        ambiguous = s["records"][-1]
        self.assertEqual(ambiguous["category"], "À classer")
        s = self.req(
            p,
            {
                "rev": 5,
                "new": {"title": "Facture", "project": project, "category": "Mon choix"},
                "name": "facture.txt",
                "data": "dGVzdA==",
                "confirm": True,
            },
        )
        self.assertEqual(s["records"][-1]["category"], "Mon choix")
        root = Path(__file__).resolve().parents[1]
        cmd = [
            sys.executable,
            str(root / "server.py"),
            "--db",
            str(self.db),
            "export-tree",
            "alice",
            self.sid,
        ]
        dest = Path(self.tmp.name) / "export"
        self.assertNotEqual(subprocess.run(cmd + [str(dest)], capture_output=True).returncode, 0)
        self.assertFalse(dest.exists())
        result = subprocess.run(
            cmd + [str(dest), "--confirm-plaintext"], check=True, capture_output=True, text=True
        )
        self.assertEqual(json.loads(result.stdout)["documents"], 5)
        exported = list(dest.rglob("*.txt"))
        files = [f for f in exported if len(f.relative_to(dest).parts) == 4]
        self.assertEqual(len(files), 5)
        self.assertTrue(
            any(
                f.read_bytes() == b"Decision fictive" and f.parent.name == "Comptes rendus"
                for f in files
            )
        )
        self.assertTrue(any(f.name.endswith(".reference.txt") for f in files))
        self.assertTrue(any(f.name.endswith(".attendue.txt") for f in files))
        self.assertTrue((dest / "Inventaire.csv").is_file())
        self.assertFalse((dest / ".INCOMPLETE").exists())
        self.assertNotEqual(
            subprocess.run(
                cmd + [str(dest), "--confirm-plaintext"], capture_output=True
            ).returncode,
            0,
        )

    def test_manual_reindex(self):
        s = self.req(
            self.path + "/upload",
            {
                "rev": 0,
                "new": {"title": "Dossier fictif"},
                "name": "x.txt",
                "data": base64.b64encode(b"convention fictive").decode(),
                "confirm": True,
                "index": False,
            },
        )
        rid = s["records"][0]["id"]
        self.assertEqual(s["records"][0]["category"], "À classer")
        self.assertEqual(
            self.req(self.path + "/document-search", {"query": "convention"})["results"], []
        )
        r = self.req(self.path + "/document-reindex", {"record": rid, "rev": 1, "confirm": True})
        self.assertEqual(r["records"][0]["category"], "Conventions")
        self.assertEqual(
            len(self.req(self.path + "/document-search", {"query": "convention"})["results"]), 1
        )

    def test_document_validation(self):
        s = self.add(0, {"kind": "document", "title": "Pièce", "check": "expected"})
        r = s["records"][0]["id"]
        data = {"rev": 1, "record": r, "name": "../unsafe.txt", "data": "dGVzdA==", "confirm": True}
        self.req(self.path + "/upload", data, 400)
        self.req(self.path + "/upload", {**data, "name": "safe.txt", "confirm": False}, 400)
        self.req(self.path + "/upload", {**data, "name": "safe.txt", "record": "0" * 32}, 409)

    def test_templates_and_recurring(self):
        s = self.add(0, {"kind": "project", "title": "Projet fictif"})
        pid = s["records"][0]["id"]
        payload = {"rev": 1, "template": "instruction", "date": "2027-01-01", "project": pid}
        p = self.req(self.path + "/template", payload)
        self.assertEqual(p["count"], 4)
        self.assertEqual(len(self.req(self.path)["records"]), 1)
        s = self.req(self.path + "/template", {**payload, "confirm": True})
        self.assertEqual(len(s["records"]), 5)
        p = self.req(self.path + "/template", {**payload, "rev": 2})
        self.assertEqual(p["count"], 0)
        s = self.add(
            2,
            {
                "kind": "task",
                "title": "Revue mensuelle",
                "due": "2027-01-31",
                "repeat": "monthly",
                "status": "todo",
                "project": pid,
            },
        )
        task = s["records"][-1]
        s = self.add(3, {**task, "status": "done"})
        self.assertEqual(s["records"][-1]["due"], "2027-02-28")
        previous = next(x for x in s["records"] if x["id"] == task["id"])
        count = len(s["records"])
        s = self.add(4, {**previous, "status": "todo"})
        s = self.add(5, {**previous, "status": "done"})
        self.assertEqual(len(s["records"]), count)
        self.req(
            self.path + "/mutate",
            {
                "rev": 6,
                "action": "upsert",
                "record": {"kind": "task", "title": "Sans date", "repeat": "daily"},
            },
            400,
        )

    def test_portable_contact_ics_roundtrip(self):
        p = {
            "rev": 0,
            "kind": "contacts",
            "text": "Nom;Organisme;Courriel;Téléphone\nPersonne fictive;Service;example@example.org;0000",
        }
        self.assertEqual(self.req(self.path + "/portable-import", p)["count"], 1)
        s = self.req(self.path + "/portable-import", {**p, "confirm": True})
        self.assertEqual(s["records"][0]["kind"], "contact")
        self.assertEqual(self.req(self.path + "/portable-import", {**p, "rev": 1})["skipped"], 1)
        raw = self.req(self.path + "/export/contacts.csv", raw=True).decode("utf-8-sig")
        self.assertEqual(advanced.contacts_csv(raw)[0]["title"], "Personne fictive")
        text = "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:Réunion fictive\nDTSTART:20270102T090000Z\nDTEND:20270102T100000Z\nEND:VEVENT\nEND:VCALENDAR"
        p = {"rev": 1, "kind": "ics", "text": text}
        self.assertEqual(self.req(self.path + "/portable-import", p)["count"], 1)
        s = self.req(self.path + "/portable-import", {**p, "confirm": True})
        self.assertEqual(s["records"][-1]["start"], "10:00")
        exported = self.req(self.path + "/export/agenda.ics", raw=True).decode()
        self.assertEqual(advanced.ics_events(exported)[0]["start"], "10:00")
        self.req(
            self.path + "/portable-import",
            {**p, "rev": 2, "text": text.replace("END:VEVENT", "RRULE:FREQ=DAILY\nEND:VEVENT")},
            400,
        )
        self.req(self.path + "/export/agenda.ics", expect=404, user="bob")

    def test_guided_checklist(self):
        s = self.add(
            0,
            {
                "kind": "task",
                "title": "Action fictive",
                "due": "2027-01-05",
                "repeat": "weekly",
                "status": "todo",
                "steps": [
                    {"title": "Première étape", "done": True},
                    {"title": "Deuxième étape", "done": False},
                ],
            },
        )
        task = s["records"][0]
        self.assertTrue(task["steps"][0]["done"])
        s = self.add(1, {**task, "status": "done"})
        self.assertEqual(
            s["records"][-1]["steps"],
            [
                {"title": "Première étape", "done": False},
                {"title": "Deuxième étape", "done": False},
            ],
        )
        self.req(
            self.path + "/mutate",
            {
                "rev": 2,
                "action": "upsert",
                "record": {
                    "kind": "task",
                    "title": "Invalid",
                    "steps": [{"title": "x", "done": "yes"}],
                },
            },
            400,
        )
        s = self.req(
            self.path + "/mutate",
            {
                "rev": 2,
                "action": "prefs",
                "prefs": {"start": "09:00", "end": "17:00", "margin": 15, "guided": True},
            },
        )
        self.assertTrue(s["prefs"]["guided"])

    def test_auth_throttle(self):
        import time

        self.st.auth_failures["127.0.0.1"] = (time.monotonic(), 12)
        self.req(self.path, expect=429)
        self.st.auth_failures.clear()
        self.req(self.path)

    def test_prefs(self):
        s = self.req(
            self.path + "/mutate",
            {
                "rev": 0,
                "action": "prefs",
                "prefs": {
                    "start": "09:00",
                    "end": "17:00",
                    "margin": 15,
                    "theme": "contrast",
                    "large_text": True,
                },
            },
        )
        self.assertEqual(s["prefs"]["theme"], "contrast")
        self.assertTrue(s["prefs"]["large_text"])

    def test_pdf_docx_extraction(self):
        import io

        try:
            from reportlab.pdfgen import canvas
            from docx import Document
        except ImportError:
            self.skipTest("ReportLab/python-docx unavailable")
        if not shutil.which("pdftotext"):
            self.skipTest("Poppler unavailable")
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf)
        pdf.drawString(72, 720, "OPERIS PDF FICTIF")
        pdf.save()
        self.assertIn("OPERIS PDF FICTIF", advanced.extract("a.pdf", buf.getvalue())[0])
        buf = io.BytesIO()
        doc = Document()
        doc.add_paragraph("OPERIS DOCX FICTIF")
        doc.save(buf)
        self.assertIn("OPERIS DOCX FICTIF", advanced.extract("a.docx", buf.getvalue())[0])

    def test_extraction(self):
        self.assertEqual(advanced.extract("a.txt", b"Simple text")[0], "Simple text")
        self.assertEqual(advanced.extract("a.txt", b"\xff")[0], "")
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            self.skipTest("Pillow unavailable")
        if not shutil.which("tesseract"):
            self.skipTest("tesseract unavailable")
        import io

        im = Image.new("RGB", (900, 180), "white")
        d = ImageDraw.Draw(im)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 52)
        d.text((20, 40), "OPERIS TEST 2027", font=font, fill="black")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        self.assertIn("OPERIS", advanced.extract("image.png", buf.getvalue())[0])


if __name__ == "__main__":
    unittest.main()
