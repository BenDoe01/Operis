"""Document regression tests. All accounts, files and external responses are synthetic."""

import base64, json, os, tempfile, threading, unittest, urllib.request, urllib.error, sys
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Handler, ThreadingHTTPServer, Problem
from connectors import Integrations, ConnectorError, SCOPES
from automation import Worker, grant, configure, status


class DocumentBatches(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.st = Store(self.root / "db.sqlite3")
        self.st.add_user("alice", "fictional-password-alice")
        self.st.add_user("bob", "fictional-password-bob")
        self.space = self.st.list("alice")[0]["id"]
        self.other = self.st.list("bob")[0]["id"]
        f = self.root / "client.json"
        f.write_text(json.dumps({"web": {"client_id": "test", "client_secret": "synthetic"}}))
        self.it = Integrations(self.st, env={"OPERIS_GOOGLE_CLIENT_FILE": str(f)})
        self.it.call = lambda *args: {
            "scope": SCOPES["drive"],
            "refresh_token": "fake-refresh",
            "access_token": "fake-access",
        }

    def tearDown(self):
        self.temp.cleanup()

    def upload(self, name="document.txt", contents=b"test", project="", rev=None, dedup=True):
        if rev is None:
            rev = self.st.fetch("alice", self.space)["rev"]
        return self.st.upload(
            "alice",
            self.space,
            {
                "rev": rev,
                "new": {"title": name, "project": project},
                "name": name,
                "data": base64.b64encode(contents).decode(),
                "confirm": True,
                "deduplicate": dedup,
            },
            self.it.vault,
        )

    def oauth_state(self):
        return parse_qs(urlsplit(self.it.oauth_start("alice", self.space, "drive")["url"]).query)[
            "state"
        ][0]

    def test_batch_dedup_project_and_version_boundaries(self):
        first = self.upload()
        again = self.upload()
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["rev"], first["rev"])
        self.assertEqual(len(again["records"]), 1)
        project = self.st.mutate(
            "alice",
            self.space,
            {
                "rev": first["rev"],
                "action": "upsert",
                "record": {"kind": "project", "title": "Autre projet"},
            },
        )
        pid = next(r["id"] for r in project["records"] if r["kind"] == "project")
        third = self.upload(project=pid)
        self.assertEqual(len([r for r in third["records"] if r["kind"] == "document"]), 2)
        self.assertEqual(len(self.upload(name="renomme.txt")["records"]), 4)
        self.assertEqual(len(self.upload(contents=b"other")["records"]), 5)
        self.assertEqual(len(self.upload(dedup=False)["records"]), 6)
        with self.assertRaises(Problem) as ex:
            self.upload(rev=0)
        self.assertEqual(ex.exception.status, 409)

    def test_download_metadata_integrity(self):
        result = self.upload()
        rid = result["records"][0]["id"]
        self.assertEqual(
            self.st.doc_download("alice", self.space, rid, 1, self.it.vault)[0], b"test"
        )
        with self.st.db() as c:
            c.execute("UPDATE document_versions SET size=1 WHERE space=?", (self.space,))
        with self.assertRaises(Problem) as ex:
            self.st.doc_download("alice", self.space, rid, 1, self.it.vault)
        self.assertEqual(ex.exception.status, 503)

    def test_oauth_cancel_during_exchange_does_not_restore_token(self):
        state = self.oauth_state()

        def fake(*args):
            self.it.disconnect("alice", self.space, "drive")
            return {"scope": SCOPES["drive"], "refresh_token": "never-store"}

        self.it.call = fake
        with self.assertRaises(ConnectorError) as ex:
            self.it.oauth_end("alice", state, "fake")
        self.assertEqual(ex.exception.status, 403)
        self.assertEqual(self.it.get(self.space, "drive"), {})
        with self.assertRaises(ConnectorError):
            self.it.oauth_end("alice", state, "fake")

    def test_oauth_password_change_invalidates_pending_state(self):
        state = self.oauth_state()
        self.st.password("alice", "new-fictional-passphrase")
        with self.assertRaises(ConnectorError):
            self.it.oauth_end("alice", state, "fake")

    def test_oauth_cookie_lax_csrf_and_actual_callback_http(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.store = self.st
        srv.integrations = self.it
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{srv.server_port}"
        self.it.env["OPERIS_GOOGLE_REDIRECT"] = base + "/oauth/google/callback"
        try:

            def post(path, data, headers):
                return urllib.request.urlopen(
                    urllib.request.Request(
                        base + path,
                        data=json.dumps(data).encode(),
                        headers={
                            "Content-Type": "application/json",
                            "X-Operis-Request": "1",
                            **headers,
                        },
                    ),
                    timeout=10,
                )

            with post(
                "/api/login",
                {"name": "alice", "password": "fictional-password-alice"},
                {"Origin": base},
            ) as r:
                cookie = r.headers["Set-Cookie"]
                self.assertIn("SameSite=Lax", cookie)
                self.assertIn("HttpOnly", cookie)
                session = cookie.split(";", 1)[0]
            hdr = {"Cookie": session, "Origin": base}
            url = "/api/spaces/" + self.space + "/integrations/oauth"
            with self.assertRaises(urllib.error.HTTPError) as e:
                post(url, {"provider": "drive"}, {**hdr, "Origin": "http://example.test"})
            self.assertEqual(e.exception.code, 403)
            self.it.env["OPERIS_GOOGLE_REDIRECT"] = "http://localhost:8095/oauth/google/callback"
            with self.assertRaises(urllib.error.HTTPError) as e:
                post(url, {"provider": "drive"}, hdr)
            self.assertEqual(e.exception.code, 409)
            self.it.env["OPERIS_GOOGLE_REDIRECT"] = base + "/oauth/google/callback"
            with post(url, {"provider": "drive"}, hdr) as r:
                state = parse_qs(urlsplit(json.load(r)["url"]).query)["state"][0]
            # Browser top-level GET with Lax cookie; actual provider is simulated.
            with urllib.request.urlopen(
                urllib.request.Request(
                    base + f"/oauth/google/callback?state={state}&code=fake",
                    headers={"Cookie": session},
                ),
                timeout=10,
            ) as r:
                self.assertEqual(r.status, 200)
            self.assertEqual(self.it.get(self.space, "drive")["refresh_token"], "fake-refresh")
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(
                    urllib.request.Request(
                        base + f"/oauth/google/callback?state={state}&code=fake",
                        headers={"Cookie": session},
                    ),
                    timeout=10,
                )
            self.assertEqual(e.exception.code, 403)
        finally:
            srv.shutdown()
            srv.server_close()
            th.join()

    def test_legacy_oauth_schema_and_readonly_doctor(self):
        import doctor, sqlite3

        db = self.root / "legacy.sqlite3"
        st = Store(db)
        st.add_user("alice", "fictional-password-alice")
        with st.db() as c:
            c.execute("UPDATE accounts SET epoch=''")
            c.execute(
                "CREATE TABLE oauth_states(state TEXT PRIMARY KEY,owner TEXT NOT NULL,space TEXT NOT NULL,provider TEXT NOT NULL,verifier TEXT NOT NULL,redirect TEXT NOT NULL,expires INTEGER NOT NULL)"
            )
        st = Store(db)
        it = Integrations(st, env=self.it.env)
        sid = st.list("alice")[0]["id"]
        self.assertIn("url", it.oauth_start("alice", sid, "drive"))
        before = db.read_bytes()
        with patch.dict(os.environ, {}, clear=True):
            report = doctor.diagnose(db, Path(str(db) + ".vault.key"))
        self.assertTrue(report["ok"])
        self.assertEqual(before, db.read_bytes())
        self.assertNotIn(str(db), json.dumps(report))

    def test_inbox_more_than_500_entries(self):
        root = self.root / "in"
        folder = root / "alice"
        folder.mkdir(parents=True)
        for i in range(510):
            (folder / f".ignore-{i:04d}").write_text("temporary")
        (folder / "z-document.txt").write_text("Document en fin de liste.")
        with patch.dict(os.environ, {"OPERIS_INBOX_ROOT": str(root)}):
            grant(self.st, "alice", self.space, "alice", None)
            configure(self.st, "alice", self.space, {"enabled": True, "rules": {}, "confirm": True})
            Worker(self.st, self.it.vault, min_age=0).cycle()
            self.assertEqual(status(self.st, "alice", self.space)["tracked"], 1)
            self.assertEqual(
                self.st.fetch("alice", self.space)["records"][0]["title"], "z-document"
            )


if __name__ == "__main__":
    unittest.main()
