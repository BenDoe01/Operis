"""Integration tests with real local HTTP and a deterministic fake provider; no external calls."""

import base64, json, os, sys, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Handler, ThreadingHTTPServer
from connectors import Integrations, SCOPES, ConnectorError


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.store = Store(cls.root / "test.sqlite3")
        for u in ("alice", "bob"):
            cls.store.add_user(u, "fictional-password-" + u)
        cls.nas = cls.root / "nas"
        cls.nas.mkdir()
        (cls.nas / "a").mkdir()
        (cls.nas / "b").mkdir()
        (cls.nas / "a" / "dossier.txt").write_text("fictif")
        (cls.nas / "b" / "prive.txt").write_text("autre")
        (cls.nas / "a" / "interdit").symlink_to(cls.nas / "b", target_is_directory=True)
        (cls.nas / "a" / "fuite.txt").symlink_to(cls.nas / "b" / "prive.txt")
        (cls.root / "client.json").write_text(
            json.dumps({"web": {"client_id": "fake", "client_secret": "fake-secret"}})
        )
        for p in ("openai", "gemini", "claude", "mistral"):
            (cls.root / p).write_text("fake-api-key")
        cls.calls = []

        def fake(url, headers=None, data=None, method="GET"):
            cls.calls.append((url, headers, data, method))
            path = urlsplit(url).path
            if url == "https://oauth2.googleapis.com/token":
                form = parse_qs(data.decode())
                if form.get("grant_type") == ["authorization_code"]:
                    return {
                        "scope": SCOPES["drive"],
                        "refresh_token": "fake-refresh",
                        "access_token": "fake",
                    }
                return {"access_token": "fake"}
            if "/drive/v3/files" in url:
                return {
                    "nextPageToken": "next",
                    "files": [
                        {
                            "id": "file1",
                            "name": "Fiche test",
                            "mimeType": "application/pdf",
                            "webViewLink": "https://drive.google.com/open?id=file1",
                        },
                        {
                            "id": "folder1",
                            "name": "Dossier",
                            "mimeType": "application/vnd.google-apps.folder",
                        },
                    ],
                }
            if "/calendar/v3/" in url:
                return {
                    "items": [
                        {
                            "id": "evt1",
                            "summary": "Réunion fictive",
                            "start": {"dateTime": "2027-01-03T10:00:00+01:00"},
                            "end": {"dateTime": "2027-01-03T11:00:00+01:00"},
                        },
                        {
                            "id": "day",
                            "summary": "Absence",
                            "start": {"date": "2027-01-03"},
                            "end": {"date": "2027-01-04"},
                        },
                    ]
                }
            if path == "/gmail/v1/users/me/messages":
                return {"messages": [{"id": "abc"}]}
            if path == "/gmail/v1/users/me/messages/abc":
                return {
                    "id": "abc",
                    "threadId": "xyz",
                    "payload": {
                        "headers": [
                            {"name": "Subject", "value": "Objet fictif"},
                            {"name": "From", "value": "fiction@example.test"},
                        ]
                    },
                }
            if url == "https://api.openai.com/v1/responses":
                return {
                    "output": [
                        {
                            "type": "message",
                            "content": [{"type": "output_text", "text": "Proposition fictive"}],
                        }
                    ],
                    "usage": {"input_tokens": 28, "output_tokens": 5, "total_tokens": 33},
                }
            if "generativelanguage.googleapis.com" in url:
                return {
                    "candidates": [{"content": {"parts": [{"text": "Proposition Gemini"}]}}],
                    "usageMetadata": {
                        "promptTokenCount": 20,
                        "candidatesTokenCount": 5,
                        "totalTokenCount": 25,
                    },
                }
            if url == "https://api.anthropic.com/v1/messages":
                return {
                    "content": [{"type": "text", "text": "Proposition Claude"}],
                    "usage": {"input_tokens": 17, "output_tokens": 5},
                }
            if url == "https://api.mistral.ai/v1/chat/completions":
                return {
                    "choices": [{"message": {"content": "Proposition Mistral"}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
                }
            if "/people/me/connections" in url:
                return {
                    "connections": [
                        {
                            "resourceName": "people/c123",
                            "names": [{"displayName": "Contact fictif"}],
                            "organizations": [{"name": "Organisme"}],
                            "emailAddresses": [{"value": "contact@example.test"}],
                            "phoneNumbers": [{"value": "000"}],
                        }
                    ],
                    "nextPageToken": "next",
                }
            raise AssertionError(url)

        cls.it = Integrations(
            cls.store,
            fake,
            {
                "OPERIS_NAS_ROOT": str(cls.nas),
                "OPERIS_GOOGLE_CLIENT_FILE": str(cls.root / "client.json"),
                "OPERIS_OPENAI_KEY_FILE": str(cls.root / "openai"),
                "OPERIS_GEMINI_KEY_FILE": str(cls.root / "gemini"),
                "OPERIS_CLAUDE_KEY_FILE": str(cls.root / "claude"),
                "OPERIS_MISTRAL_KEY_FILE": str(cls.root / "mistral"),
            },
        )
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.store = cls.store
        cls.server.integrations = cls.it
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def call(self, path, b=None, expect=200, user="alice", raw=False):
        h = {
            "Authorization": "Basic "
            + base64.b64encode((user + ":fictional-password-" + user).encode()).decode()
        }
        if b is not None:
            h.update({"Content-Type": "application/json", "X-Operis-Request": "1"})
        r = urllib.request.Request(
            "http://127.0.0.1:" + str(self.port) + path,
            data=json.dumps(b).encode() if b is not None else None,
            headers=h,
        )
        try:
            with urllib.request.urlopen(r, timeout=10) as res:
                self.assertEqual(res.status, expect)
                body = res.read()
                return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, expect, e.read())

    def space(self, user="alice"):
        return self.store.create(user, "Fictif")["id"]

    def op(self, s, op, b=None, expect=200, user="alice"):
        return self.call(
            f"/api/spaces/{s}/integrations" + ("/" + op if op else ""), b, expect, user
        )

    def connect(self, s, p):
        self.it.set(s, p, {"refresh_token": "fake", "scope": SCOPES[p]})

    def test_claude_mistral_shared_quota(self):
        s = self.space()
        self.it.grant_ai("alice", s, "claude", "test-model", 2)
        self.it.grant_ai("alice", s, "mistral", "test-model", 2)
        b = {"provider": "claude", "mode": "summary", "text": "Texte fictif", "consent": True}
        r = self.op(s, "ai", b)
        self.assertEqual(r["usage"]["total"], 22)
        self.assertEqual(json.loads(self.calls[-1][2])["max_tokens"], 512)
        r = self.op(s, "ai", b)
        self.assertTrue(r["cached"])
        r = self.op(s, "ai", {**b, "provider": "mistral"})
        self.assertEqual(r["usage"]["total"], 15)
        self.assertEqual(json.loads(self.calls[-1][2])["max_tokens"], 512)
        self.op(s, "ai", {**b, "text": "Autre extrait"}, 429)
        self.assertEqual(self.op(s, "")["ai_meter"]["reported_total"], 37)

    def test_people_select_contact(self):
        s = self.space()
        self.connect(s, "people")
        r = self.op(s, "google", {"provider": "people"})
        self.assertEqual(r["next"], "next")
        self.assertIn("personFields=", self.calls[-1][0])
        p = {"token": r["items"][0]["token"], "rev": 0}
        state = self.op(s, "select", p)
        contact = state["records"][0]
        self.assertEqual(contact["kind"], "contact")
        self.assertEqual(contact["email"], "contact@example.test")
        self.assertTrue(self.op(s, "select", {**p, "rev": 1})["duplicate"])
        self.op(s, "disconnect", {"provider": "people"})
        self.op(s, "select", {**p, "rev": 1}, 403)

    def test_nas_brand_source_isolation(self):
        s = self.space()
        self.it.grant_nas("alice", s, "a", "qnap", "smb", "qnap-demo")
        tok = self.op(s, "nas", {})["items"][0]["token"]
        status = self.op(s, "")["nas"]
        self.assertEqual(status["brand"], "qnap")
        state = self.op(s, "select", {"token": tok, "rev": 0})
        rid = state["records"][0]["id"]
        self.it.grant_nas("alice", s, "a", "ugreen", "nfs", "ugreen-demo")
        self.call(f"/api/spaces/{s}/nas/{rid}", expect=403)
        self.op(s, "select", {"token": tok, "rev": 1}, 403)
        self.assertEqual(self.op(s, "")["nas"]["brand"], "ugreen")

    def test_default_off_and_private(self):
        s = self.space()
        status = self.op(s, "")
        self.assertFalse(status["nas"]["enabled"])
        self.assertFalse(status["drive"]["connected"])
        self.assertFalse(status["openai"]["enabled"])
        self.op(s, "nas", {}, 403)
        self.op(s, "google", {"provider": "drive"}, 403)
        self.op(s, "", expect=404, user="bob")

    def test_nas_traversal_and_download(self):
        s = self.space()
        self.it.grant_nas("alice", s, "a")
        result = self.op(s, "nas", {"path": ""})
        self.assertEqual([x["title"] for x in result["items"]], ["dossier.txt"])
        self.op(s, "nas", {"path": "../b"}, 400)
        self.op(s, "nas", {"path": "interdit"}, 404)
        item = result["items"][0]
        data = self.op(s, "select", {"token": item["token"], "rev": 0})
        r = data["records"][0]
        self.assertEqual(r["external"]["provider"], "nas")
        self.assertEqual(self.call(f"/api/spaces/{s}/nas/{r['id']}", raw=True), b"fictif")
        self.call(f"/api/spaces/{s}/nas/{r['id']}", expect=404, user="bob")
        self.assertTrue(self.op(s, "select", {"token": item["token"], "rev": 1})["duplicate"])
        self.assertEqual((self.nas / "a" / "dossier.txt").read_text(), "fictif")
        self.op(s, "nas-disable", {})
        self.assertFalse(self.op(s, "")["nas"]["enabled"])
        self.call(f"/api/spaces/{s}/nas/{r['id']}", expect=403)
        self.op(s, "select", {"token": item["token"], "rev": 1}, 403)

    def test_selection_binding_and_tamper(self):
        s, t = self.space(), self.space()
        self.it.grant_nas("alice", s, "a")
        tok = self.op(s, "nas", {})["items"][0]["token"]
        self.op(t, "select", {"token": tok, "rev": 0}, 403)
        self.op(s, "select", {"token": tok + "Z", "rev": 0}, 403)

    def test_google_oauth_state_and_scope(self):
        s = self.space()
        r = self.op(s, "oauth", {"provider": "drive"})
        q = parse_qs(urlsplit(r["url"]).query)
        self.assertEqual(q["scope"], [SCOPES["drive"]])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        state = q["state"][0]
        self.call(f"/oauth/google/callback?state={state}&code=fake", expect=403, user="bob")
        self.call(f"/oauth/google/callback?state={state}&code=fake", raw=True)
        self.call(f"/oauth/google/callback?state={state}&code=fake", expect=403)
        self.assertTrue(self.op(s, "")["drive"]["connected"])
        self.op(s, "disconnect", {"provider": "drive"})
        self.assertFalse(self.op(s, "")["drive"]["connected"])

    def test_drive_metadata_and_dedup(self):
        s = self.space()
        self.connect(s, "drive")
        result = self.op(s, "google", {"provider": "drive"})
        self.assertEqual(result["next"], "next")
        self.assertTrue(result["truncated"])
        item = result["items"][0]
        r = self.op(s, "select", {"token": item["token"], "rev": 0})
        self.assertEqual(r["records"][0]["location"], "https://drive.google.com/open?id=file1")
        self.assertTrue(self.op(s, "select", {"token": item["token"], "rev": 1})["duplicate"])
        self.assertNotIn("refresh_token", json.dumps(r))
        self.assertIn("fields=", self.calls[-1][0])
        self.assertNotIn("alt=media", self.calls[-1][0])
        self.op(s, "disconnect", {"provider": "drive"})
        self.op(s, "select", {"token": item["token"], "rev": 1}, 403)

    def test_calendar_snapshot_protected(self):
        s = self.space()
        self.connect(s, "calendar")
        result = self.op(s, "google", {"provider": "calendar", "date": "2027-01-03"})
        self.assertFalse(result["items"][1]["token"])
        r = self.op(s, "select", {"token": result["items"][0]["token"], "rev": 0})
        event = r["records"][0]
        self.assertEqual(event["start"], "10:00")
        self.call(
            f"/api/spaces/{s}/mutate",
            {"rev": 1, "action": "upsert", "record": {**event, "start": "08:00"}},
            409,
        )

    def test_gmail_metadata_only(self):
        s = self.space()
        self.connect(s, "gmail")
        r = self.op(s, "google", {"provider": "gmail"})
        self.assertEqual(r["items"][0]["title"], "Objet fictif")
        self.assertIn("format=metadata", self.calls[-1][0])
        result = self.op(s, "select", {"token": r["items"][0]["token"], "rev": 0})
        self.assertIn("fiction@example.test", result["records"][0]["body"])

    def test_calendar_complete_busy_and_booking_conflict(self):
        s = self.space()
        self.connect(s, "calendar")
        r = self.op(s, "calendar-sync", {"date": "2027-01-03", "rev": 0})
        self.assertEqual(r["calendar_busy"]["2027-01-03"]["ranges"], [[0, 1440]])
        task = self.call(
            f"/api/spaces/{s}/mutate",
            {
                "rev": 1,
                "action": "upsert",
                "record": {"kind": "task", "title": "Fictif", "status": "todo"},
            },
        )["records"][0]
        self.call(
            f"/api/spaces/{s}/mutate",
            {
                "rev": 2,
                "action": "upsert",
                "record": {
                    "kind": "event",
                    "title": "Travail",
                    "date": "2027-01-03",
                    "start": "12:00",
                    "end": "13:00",
                    "task": task["id"],
                },
            },
            409,
        )
        self.op(s, "calendar-sync", {"date": "2027-01-03", "rev": 1}, 409)

    def test_encrypted_secret_and_cache(self):
        s = self.space()
        self.connect(s, "drive")
        self.it.grant_ai("alice", s, "openai", "model-test", 2)
        b = {"provider": "openai", "mode": "summary", "text": "Fictif", "consent": True}
        self.op(s, "ai", b)
        with self.store.db() as c:
            val = c.execute(
                "SELECT data FROM integration_settings WHERE space=? AND provider='drive'", (s,)
            ).fetchone()[0]
            cached = c.execute("SELECT result FROM ai_calls WHERE space=?", (s,)).fetchone()[0]
        self.assertTrue(val.startswith("v1:"))
        self.assertNotIn("fake", val)
        self.assertTrue(cached.startswith("v1:"))
        self.assertNotIn("Proposition fictive", cached)
        other = Integrations(self.store, self.it.call, self.it.env)
        self.assertEqual(other.get(s, "drive")["refresh_token"], "fake")
        self.assertTrue(other.ai("alice", s, b)["cached"])
        from vault import VaultError

        with self.assertRaises(VaultError):
            Integrations(
                self.store,
                self.it.call,
                {**self.it.env, "OPERIS_VAULT_KEY_FILE": str(self.root / "missing-key")},
            )
        with self.assertRaises(VaultError):
            self.it.vault.open(val, "integration:wrong:drive")

    def test_ai_consent_cache_budget(self):
        s = self.space()
        self.it.grant_ai("alice", s, "openai", "model-test", 1)
        b = {"provider": "openai", "mode": "summary", "text": "Extrait fictif", "consent": False}
        n = len(self.calls)
        self.op(s, "ai", b, 403)
        self.assertEqual(len(self.calls), n)
        b["consent"] = True
        r = self.op(s, "ai", b)
        self.assertFalse(r["cached"])
        self.assertEqual(r["usage"]["total"], 33)
        sent = json.loads(self.calls[-1][2])
        self.assertEqual(sent["input"], "Extrait fictif")
        self.assertFalse(sent["store"])
        self.assertEqual(sent["max_output_tokens"], 512)
        n = len(self.calls)
        self.assertTrue(self.op(s, "ai", b)["cached"])
        self.assertEqual(len(self.calls), n)
        self.op(s, "ai", {**b, "text": "Autre extrait"}, 429)
        self.op(s, "ai-disable", {"provider": "openai"})
        self.op(s, "ai", b, 403)

    def test_gemini_and_cache_isolation(self):
        s, t = self.space(), self.space()
        for x in (s, t):
            self.it.grant_ai("alice", x, "gemini", "model-test", 2)
        b = {"provider": "gemini", "mode": "actions", "text": "Fictif", "consent": True}
        self.assertFalse(self.op(s, "ai", b)["cached"])
        r = self.op(t, "ai", b)
        self.assertFalse(r["cached"])
        self.assertEqual(r["usage"]["total"], 25)
        self.assertTrue(self.op(t, "ai", b)["cached"])


if __name__ == "__main__":
    unittest.main()
