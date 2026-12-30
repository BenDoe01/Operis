import base64, json, os, sys, tempfile, threading, unittest, urllib.request, urllib.error, subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Handler, ThreadingHTTPServer, new_state, imported_state, Problem


class OperisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "test.sqlite3"
        cls.store = Store(cls.db)
        cls.store.add_user("alice", "fictional-password-alpha")
        cls.store.add_user("bob", "fictional-password-bravo")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.store = cls.store
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def request(self, path, body=None, user="alice", expect=200, extra=None):
        auth = {"alice": "fictional-password-alpha", "bob": "fictional-password-bravo"}
        headers = {}
        if user:
            headers["Authorization"] = (
                "Basic " + base64.b64encode((user + ":" + auth.get(user, "bad")).encode()).decode()
            )
        if body is not None:
            headers.update({"Content-Type": "application/json", "X-Operis-Request": "1"})
        if extra:
            headers.update(extra)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, expect)
                return (
                    json.loads(r.read())
                    if "json" in r.headers["Content-Type"]
                    else r.read().decode()
                )
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, expect, e.read().decode())

    def space(self, user="alice"):
        return self.request("/api/spaces", {"name": "Fictif"}, user, 201)["id"]

    def modify(self, i, rev, record, expect=200, user="alice"):
        return self.request(
            f"/api/spaces/{i}/mutate",
            {"rev": rev, "action": "upsert", "record": record},
            user,
            expect,
        )

    def test_auth_isolation(self):
        self.request("/api/spaces", user=None, expect=401)
        self.request("/api/spaces", user="wrong", expect=401)
        i = self.space()
        self.assertNotIn(i, [x["id"] for x in self.request("/api/spaces", user="bob")["spaces"]])
        self.request("/api/spaces/" + i, user="bob", expect=404)
        self.modify(i, 0, {"kind": "task", "title": "Intrusion"}, 404, "bob")

    def test_title_only_and_persistence(self):
        i = self.space()
        s = self.modify(i, 0, {"kind": "task", "title": "Tâche fictive"})
        self.assertEqual(s["records"][0]["status"], "inbox")
        self.assertEqual(Store(self.db).fetch("alice", i)["records"], s["records"])
        self.assertGreater(len(s["journal"]), 0)

    def test_cross_space_reference(self):
        a, b = self.space(), self.space()
        s = self.modify(a, 0, {"kind": "project", "title": "Projet"})
        self.modify(b, 0, {"kind": "task", "title": "Tâche", "project": s["records"][0]["id"]}, 400)
        self.assertEqual(self.request("/api/spaces/" + b)["rev"], 0)

    def test_stale_revision(self):
        i = self.space()
        self.modify(i, 0, {"kind": "task", "title": "A"})
        self.modify(i, 0, {"kind": "task", "title": "B"}, 409)
        self.assertEqual(len(self.request("/api/spaces/" + i)["records"]), 1)

    def test_document_restore(self):
        i = self.space()
        s = self.modify(i, 0, {"kind": "project", "title": "Jardin A - 2027"})
        p = s["records"][0]["id"]
        s = self.modify(
            i,
            1,
            {"kind": "document", "title": "Pièce", "location": "NAS / fictif.docx", "project": p},
        )
        s = self.modify(
            i, 2, {"kind": "decision", "title": "Décision", "body": "Texte fictif", "project": p}
        )
        restore = self.request(
            "/api/import",
            {
                "format": "operis-1",
                "name": "Copie",
                "records": s["records"],
                "journal": s["journal"],
                "prefs": s["prefs"],
            },
            expect=201,
        )
        r = self.request("/api/spaces/" + restore["id"])
        self.assertEqual(r["records"], s["records"])
        self.assertEqual(r["records"][1]["check"], "unverified")
        self.assertNotEqual(i, restore["id"])
        self.assertEqual(len(r["journal"]), 4)

    def test_archive_references(self):
        i = self.space()
        s = self.modify(i, 0, {"kind": "project", "title": "Projet"})
        p = s["records"][0]["id"]
        s = self.modify(i, 1, {"kind": "task", "title": "Tâche", "project": p})
        t = s["records"][1]["id"]
        self.request(
            f"/api/spaces/{i}/mutate", {"rev": 2, "action": "archive", "id": p}, expect=400
        )
        self.request(f"/api/spaces/{i}/mutate", {"rev": 2, "action": "archive", "id": t})
        r = self.request(f"/api/spaces/{i}/mutate", {"rev": 3, "action": "restore", "id": t})
        self.assertFalse(r["records"][1]["archived"])

    def test_planning_collision(self):
        i = self.space()
        s = self.modify(
            i,
            0,
            {
                "kind": "task",
                "title": "Tâche",
                "due": "2027-01-03",
                "duration": 60,
                "status": "todo",
            },
        )
        t = s["records"][0]["id"]
        s = self.modify(
            i,
            1,
            {
                "kind": "event",
                "title": "Réunion",
                "date": "2027-01-02",
                "start": "10:00",
                "end": "11:00",
            },
        )
        self.modify(
            i,
            2,
            {
                "kind": "event",
                "title": "Travail",
                "date": "2027-01-02",
                "start": "09:30",
                "end": "10:30",
                "task": t,
                "margin": 15,
            },
            409,
        )
        self.modify(
            i,
            2,
            {
                "kind": "event",
                "title": "Travail",
                "date": "2027-01-02",
                "start": "11:00",
                "end": "12:00",
                "task": t,
                "margin": 15,
            },
            409,
        )
        s = self.modify(
            i,
            2,
            {
                "kind": "event",
                "title": "Travail",
                "date": "2027-01-02",
                "start": "11:15",
                "end": "12:15",
                "task": t,
                "margin": 15,
            },
        )
        self.assertEqual(s["records"][0]["due"], "2027-01-03")

    def test_csrf_and_invalid_input(self):
        i = self.space()
        self.request("/api/spaces", {"name": "Non"}, expect=403, extra={"X-Operis-Request": "0"})
        self.request(
            "/api/spaces", {"name": "Non"}, expect=403, extra={"Origin": "http://example.test"}
        )
        self.modify(i, 0, {"kind": "task", "title": " ", "duration": 0}, 400)
        self.modify(
            i,
            0,
            {
                "kind": "event",
                "title": "Invalid",
                "date": "2027-02-31",
                "start": "10:00",
                "end": "09:00",
            },
            400,
        )
        self.assertEqual(self.request("/api/spaces/" + i)["rev"], 0)

    def test_backup_command(self):
        i = self.space()
        state = self.modify(i, 0, {"kind": "task", "title": "Sauvegarde persistante"})
        target = Path(self.tmp.name) / "copy.sqlite3"
        cmd = [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "server.py"),
            "--db",
            str(self.db),
            "backup",
            str(target),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        restored = Store(target).fetch("alice", i)
        self.assertEqual(restored["records"], state["records"])
        self.assertEqual(restored["rev"], 1)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_invalid_import(self):
        i = self.space()
        before = len(self.request("/api/spaces")["spaces"])
        self.request(
            "/api/import",
            {
                "format": "operis-1",
                "name": "Invalide",
                "records": [{"kind": "task", "id": "bad", "title": "A"}],
                "journal": [],
                "prefs": new_state()["prefs"],
            },
            expect=400,
        )
        self.assertEqual(len(self.request("/api/spaces")["spaces"]), before)

    def test_context_contacts_relance_versions(self):
        i = self.space()
        state = self.modify(
            i,
            0,
            {"kind": "project", "title": "Dossier fictif", "favorite": True, "due": "2027-03-01"},
        )
        p = state["records"][0]["id"]
        state = self.modify(
            i,
            1,
            {"kind": "contact", "title": "Interlocuteur fictif", "organisation": "Commune fictive"},
        )
        c = state["records"][1]["id"]
        state = self.modify(
            i,
            2,
            {
                "kind": "task",
                "title": "Attendre une réponse",
                "project": p,
                "contact": c,
                "status": "waiting",
                "followup": "2027-01-03",
            },
        )
        t = state["records"][2]["id"]
        state = self.modify(
            i, 3, {"kind": "task", "title": "Sous-tâche", "project": p, "parent": t}
        )
        self.modify(i, 4, {**state["records"][2], "parent": state["records"][3]["id"]}, 400)
        state = self.modify(
            i, 4, {"kind": "document", "title": "Pièce attendue", "project": p, "check": "expected"}
        )
        state = self.modify(
            i, 5, {"kind": "decision", "title": "Décision fictive", "project": p, "body": "V1"}
        )
        state = self.modify(i, 6, {**state["records"][-1], "body": "V2"})
        self.assertEqual(state["records"][-1]["history"][0]["body"], "V1")
        reviewed = self.request(f"/api/spaces/{i}/mutate", {"rev": 7, "action": "review", "id": p})
        self.assertTrue(reviewed["records"][0]["reviewed_at"])
        self.assertEqual(reviewed["journal"][-1]["project"], p)
        self.assertEqual(reviewed["records"][2]["followup"], "2027-01-03")

    def test_office_exports(self):
        i = self.space()
        state = self.modify(i, 0, {"kind": "project", "title": "Projet fictif"})
        p = state["records"][0]["id"]
        self.modify(i, 1, {"kind": "task", "title": "=FICTIF", "project": p})
        import zipfile, io, xml.etree.ElementTree as ET

        def getraw(suffix):
            import urllib.request, base64

            url = f"http://127.0.0.1:{self.port}/api/spaces/{i}/export/" + suffix
            # same credentials as request helper
            req = urllib.request.Request(
                url,
                headers={
                    "Authorization": "Basic "
                    + base64.b64encode(b"alice:fictional-password-alpha").decode()
                },
            )
            return urllib.request.urlopen(req, timeout=10).read()

        # Real HTTP output checked as OOXML; optional native readers exercised separately.
        with zipfile.ZipFile(io.BytesIO(getraw(p + ".docx"))) as z:
            self.assertIn("Projet fictif", z.read("word/document.xml").decode())
        with zipfile.ZipFile(io.BytesIO(getraw("tasks.xlsx"))) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("=FICTIF", xml)
            self.assertNotIn("<ns0:f>", xml)

    def test_csv_preview_atomic_duplicate(self):
        i = self.space()
        text = "Titre;État;Échéance;Relance;Priorité;Durée (min)\nAction fictive;En attente;2027-01-03;2027-01-02;1;30\n"
        path = f"/api/spaces/{i}/import-csv"
        p = self.request(path, {"rev": 0, "csv": text})
        self.assertEqual(p["count"], 1)
        self.assertEqual(self.request(f"/api/spaces/{i}")["records"], [])
        r = self.request(path, {"rev": 0, "csv": text, "confirm": True})
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["records"][0]["followup"], "2027-01-02")
        r = self.request(path, {"rev": 1, "csv": text, "confirm": True})
        self.assertEqual(r["skipped"], 1)
        self.assertEqual(r["rev"], 1)
        self.request(
            path, {"rev": 1, "csv": "Titre;Projet\nTâche;Inconnu", "confirm": True}, expect=400
        )
        self.assertEqual(len(self.request(f"/api/spaces/{i}")["records"]), 1)

    def test_static(self):
        self.assertIn("Operis", self.request("/"))
        self.assertIn("planDay", self.request("/planner.js"))
        self.request("/server.py", expect=404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
