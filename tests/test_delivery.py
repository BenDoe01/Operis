"""Non-destructive, isolated round trips using the actual CLI and encrypted files."""

from pathlib import Path
import tempfile, json, os, sys, base64, unittest, subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import Store, Problem
from connectors import Integrations
from doctor import diagnose
from vault import VaultError


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "data"
        self.st = Store(self.path)
        self.st.add_user("one", "example-test-password-one")
        self.space = self.st.list("one")[0]["id"]
        self.it = Integrations(self.st, env={})
        self.db = self.root / "restored"
        self.key = self.root / "restored.key"

    def cli(self, *args, body=None, expect=0):
        restore = args[0] == "restore-stream"
        env = {
            **os.environ,
            "OPERIS_DB": str(self.db if restore else self.path),
            "OPERIS_VAULT_KEY_FILE": str(self.key if restore else self.it.vault.path),
        }
        res = subprocess.run(
            [sys.executable, "server.py", *args],
            cwd=ROOT,
            input=body,
            capture_output=True,
            env=env,
            timeout=30,
        )
        self.assertEqual(res.returncode, expect, res.stderr)
        return res.stdout

    def backup(self):
        key = self.cli("backup-stream", "key")
        self.assertEqual(len(key), 32)
        db = self.cli("backup-stream", "database")
        self.assertTrue(db.startswith(b"SQLite format 3"))
        return key + db

    def test_verified_restore_and_no_overwrite(self):
        self.st.set_language("one", "en")
        blob = b"fictional contents"
        rec = self.st.upload(
            "one",
            self.space,
            {
                "rev": 0,
                "new": {"title": "Archive"},
                "name": "file.txt",
                "data": base64.b64encode(blob).decode(),
                "confirm": True,
            },
            self.it.vault,
        )["records"][0]
        with self.st.db() as c:
            c.execute(
                "INSERT INTO document_automation(space,inbox,enabled) VALUES(?,?,1)",
                (self.space, "inbox"),
            )
        stream = self.backup()
        self.assertTrue(
            json.loads(self.cli("restore-stream", "--check", body=stream))["key_confirmed"]
        )
        self.assertFalse(self.db.exists() or self.key.exists())
        result = json.loads(self.cli("restore-stream", "--restore-empty", body=stream))
        self.assertEqual(result["documents"], 1)
        self.assertTrue(result["restored"])
        before = self.db.read_bytes()
        self.cli("restore-stream", "--restore-empty", body=stream, expect=1)
        self.assertEqual(before, self.db.read_bytes())
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
        restored = Store(self.db)
        self.assertEqual(restored.language("one"), "en")
        with restored.db() as c:
            self.assertEqual(c.execute("SELECT enabled FROM document_automation").fetchone()[0], 0)
        it = Integrations(restored, env={"OPERIS_VAULT_KEY_FILE": str(self.key)})
        self.assertEqual(restored.doc_download("one", self.space, rec["id"], 1, it.vault)[0], blob)
        self.assertTrue(diagnose(self.db, self.key)["ok"])

    def test_bad_key_incomplete_and_existing_volumes(self):
        b = self.backup()
        for invalid in (b[:12], b[:71], os.urandom(32) + b[32:]):
            self.cli("restore-stream", "--restore-empty", body=invalid, expect=1)
            self.assertFalse(self.db.exists() or self.key.exists())
        self.key.write_bytes(b"existing")
        self.cli("restore-stream", "--restore-empty", body=b, expect=1)
        self.assertEqual(self.key.read_bytes(), b"existing")
        self.assertFalse(self.db.exists())

    def test_missing_key_even_before_first_upload(self):
        self.it.vault.path.unlink()
        with self.assertRaises(VaultError):
            Integrations(self.st, env={})
        self.assertFalse(self.it.vault.path.exists())

    def test_language_migration_and_account_scope(self):
        self.st.add_user("two", "example-test-password-two")
        with self.st.db() as c:
            c.execute("ALTER TABLE accounts DROP COLUMN language")
        migrated = Store(self.path)
        self.assertEqual(migrated.language("one"), "fr")
        migrated.set_language("one", "en")
        self.assertEqual(Store(self.path).language("one"), "en")
        self.assertEqual(migrated.language("two"), "fr")
        for code in (None, "", ["en"], "EN", "fr-FR", "de"):
            with self.assertRaises(Problem):
                migrated.set_language("one", code)
        self.assertEqual(migrated.fetch("one", self.space)["rev"], 0)

    def test_localised_ai_cache(self):
        k = self.root / "openai.key"
        k.write_text("test-only")
        sent = []

        def fake(url, headers, data, method):
            sent.append(json.loads(data))
            return {
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]
            }

        it = Integrations(self.st, fake, {"OPERIS_OPENAI_KEY_FILE": str(k)})
        it.grant_ai("one", self.space, "openai", "test", 3)
        prompt = {"text": "Test", "provider": "openai", "mode": "summary", "consent": True}
        for lang in ("fr", "en", "fr"):
            self.st.set_language("one", lang)
            it.ai("one", self.space, prompt)
        self.assertEqual(len(sent), 2)
        self.assertIn("français", sent[0]["instructions"])
        self.assertIn("English", sent[1]["instructions"])

    def test_template_switch_preserves_existing_content(self):
        project = self.st.mutate(
            "one",
            self.space,
            {"action": "upsert", "rev": 0, "record": {"kind": "project", "title": "Aujourd’hui"}},
        )
        body = {
            "template": "meeting",
            "date": "2027-01-01",
            "rev": 1,
            "project": project["records"][0]["id"],
            "confirm": True,
        }
        self.st.set_language("one", "en")
        first = self.st.apply_template("one", self.space, body)
        self.assertEqual(first["records"][1]["title"], "Prepare the agenda")
        self.st.set_language("one", "fr")
        second = self.st.apply_template("one", self.space, {**body, "rev": 2})
        self.assertEqual(first["records"], second["records"])
