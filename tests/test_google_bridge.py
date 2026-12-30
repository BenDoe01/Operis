import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit
from server import Store, apply_change, new_state, Problem, verify_backup
from connectors import Integrations, SCOPES, ConnectorError
from calendar_bridge import exchange
from advanced import ics_export

class GoogleBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self.tmp.name)/"db.sqlite3")
        self.st.add_user("admin", "example-password-long", "admin")
        self.st.add_user("alice", "example-password-long", "user")
        self.space = self.st.create("alice", "Example")["id"]
        self.remote = {}
        def fake(url, headers=None, data=None, method="GET"):
            path = urlsplit(url).path
            if url == "https://oauth2.googleapis.com/token":
                return {"access_token": "simulated"}
            if path.endswith("/calendars") and method == "POST":
                return {"id": "test@example.invalid"}
            if path.endswith("/events") and method == "GET":
                return {"items": list(self.remote.values())}
            if path.endswith("/events") and method == "POST":
                event = json.loads(data)
                event["etag"] = '"1"'
                self.remote[event["id"]] = event
                return event
            rid = path.rsplit("/", 1)[-1]
            if method == "PATCH":
                assert headers["If-Match"] == self.remote[rid]["etag"]
                self.remote[rid].update(json.loads(data))
                self.remote[rid]["etag"] = '"2"'
                return self.remote[rid]
            if method == "DELETE":
                assert headers["If-Match"] == self.remote[rid]["etag"]
                self.remote[rid]["status"] = "cancelled"
                return {}
            raise AssertionError((method, path))
        self.it = Integrations(self.st, fake, env={})
        self.credentials = {"client_id": "fake.apps.googleusercontent.com","client_secret": "fake-secret-long","confirm": True}
    def tearDown(self):
        self.tmp.cleanup()
    def configure(self):
        self.it.configure_google("admin", self.credentials)
        self.it.set(self.space, "calendar-write", {"refresh_token":"fake-token","scope":SCOPES["calendar-write"]})
    def test_admin_and_vault(self):
        with self.assertRaises(ConnectorError):
            self.it.configure_google("alice", self.credentials)
        self.configure()
        self.assertNotIn("client_secret", self.it.google_status())
        self.assertNotIn(b"fake-secret-long", self.st.path.read_bytes())
        self.assertTrue(self.it.google_status()["configured"])
        self.assertTrue(self.it.google_config()["client_secret"])
        with self.assertRaises(ConnectorError):
            self.it.configure_google("admin", self.credentials)
        self.assertTrue(verify_backup(self.st.path, str(self.st.path)+".vault.key")["key_confirmed"])
    def sync(self, action="sync", **extra):
        return exchange(self.it, "alice", self.space, {"action":action,"confirm":True,"rev":self.st.fetch("alice",self.space)["rev"],**extra})
    def event(self, **kw):
        s=self.st.fetch("alice",self.space)
        return self.st.mutate("alice", self.space, {"rev":s["rev"],"action":"upsert","record":{"kind":"event","title":"Congés","date":"2027-02-15","all_day":True,"end_date":"2027-02-19","google_sync":True,**kw}})
    def test_bidir_and_conflict(self):
        self.configure()
        self.sync("create")
        local = self.event()["records"][0]
        self.assertIn(b"DTEND;VALUE=DATE:20270220", ics_export([local]))
        self.assertEqual(self.sync()["changes"]["created"], 1)
        rid = next(iter(self.remote))
        self.assertEqual(self.remote[rid]["end"], {"date":"2027-02-20"})
        self.assertEqual(self.sync()["changes"]["created"], 0)
        self.remote[rid]["summary"] = "Congés modifiés"
        self.assertEqual(self.sync()["changes"]["updated_operis"], 1)
        local = self.st.fetch("alice",self.space)["records"][0]
        self.event(**{**local, "title":"Local"})
        self.assertEqual(self.sync()["changes"]["updated_google"], 1)
        local = self.st.fetch("alice",self.space)["records"][0]
        self.event(**{**local, "title":"Local 2"})
        self.remote[rid]["summary"]="Google 2"
        self.assertEqual(self.sync()["changes"]["conflicts"], 1)
        self.assertEqual(self.remote[rid]["summary"],"Google 2")
    def test_remote_import_and_private_event(self):
        self.configure()
        self.sync("create")
        self.event(google_sync=False)
        self.remote["google-new"]={"id":"google-new","etag":'"1"',"summary":"Absence","start":{"date":"2027-02-15"},"end":{"date":"2027-02-17"}}
        self.assertEqual(self.sync()["changes"]["imported"], 1)
        self.assertEqual(len(self.remote),1)
        self.assertEqual(len(self.st.fetch("alice",self.space)["records"]),2)
        self.assertEqual(self.sync()["changes"]["imported"], 0)
    def test_all_day_validation(self):
        with self.assertRaises(Problem):
            self.event(end_date="2027-02-14")

if __name__ == "__main__":
    unittest.main()
