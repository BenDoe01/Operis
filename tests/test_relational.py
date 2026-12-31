import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from server import Store, apply_change, new_state, uid, Problem
import relational


class RelationalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "legacy.sqlite3"
        self.owner = "test.owner"
        self.space = uid()
        self.state = new_state()

    def add(self, **record):
        self.state = apply_change(self.state, {"action":"upsert","record":record})
        return self.state["records"][-1]

    def legacy(self, corrupt=False):
        p = self.add(kind="project", title="Example project")
        contact = self.add(kind="contact", title="Example partner")
        parent = self.add(kind="task", title="Parent", status="todo", project=p["id"], contact=contact["id"])
        self.add(kind="task", title="Child", project=p["id"], parent=parent["id"])
        self.add(kind="event", title="Slot", project=p["id"], task=parent["id"], date="2027-01-03", start="09:00", end="10:00")
        self.add(kind="document", title="Expected attachment", project=p["id"], check="expected")
        self.add(kind="note", title="Note", project=p["id"])
        self.add(kind="decision", title="Decision", project=p["id"])
        if corrupt:
            parent["project"] = uid()
        with sqlite3.connect(self.db) as c:
            c.execute("CREATE TABLE accounts(name TEXT PRIMARY KEY,salt TEXT NOT NULL,digest TEXT NOT NULL)")
            c.execute("INSERT INTO accounts VALUES (?,?,?)", (self.owner,"salt","digest"))
            c.execute("CREATE TABLE spaces(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(name), name TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL)")
            c.execute("INSERT INTO spaces VALUES (?,?,?,?,?)", (self.space,self.owner,"Legacy",42,json.dumps(self.state)))
        return p, parent

    def test_lossless_and_idempotent(self):
        p, task = self.legacy()
        st = Store(self.db)
        expected = {"id":self.space,"name":"Legacy","rev":42,**self.state}
        self.assertEqual(st.fetch(self.owner,self.space),expected)
        self.assertEqual(Store(self.db).fetch(self.owner,self.space),expected)
        with st.db() as c:
            self.assertEqual(relational.schema_version(c),2)
            self.assertEqual(c.execute("SELECT count(*) FROM records").fetchone()[0],8)
            self.assertEqual(c.execute("SELECT count(*) FROM tasks").fetchone()[0],2)
            self.assertNotIn("records",json.loads(c.execute("SELECT settings FROM spaces").fetchone()[0]))
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
        result=st.mutate(self.owner,self.space,{"action":"upsert","rev":42,"record":{**task,"title":"Updated"}})
        self.assertEqual(result["rev"],43)
        self.assertEqual(st.fetch(self.owner,self.space),result)
        with st.db() as c:
            self.assertEqual(c.execute("SELECT title FROM records WHERE id=?",(task["id"],)).fetchone()[0],"Updated")
            self.assertEqual(c.execute("SELECT count(*) FROM tasks").fetchone()[0],2)

    def test_v1_migration_preserves_existing_rows(self):
        self.legacy()
        st = Store(self.db)
        # Reproduce the old typed schema without the new workflow fields.
        with st.db() as c:
            for table in ("projects", "tasks"):
                c.execute(f"DROP INDEX {table}_business_reference")
                for field in list(relational.WORKFLOW_FIELDS) + (["actual_minutes"] if table == "tasks" else []):
                    c.execute(f'ALTER TABLE {table} DROP COLUMN "{field}"')
            c.execute("DELETE FROM schema_migrations WHERE version=2")
            row = c.execute("SELECT * FROM spaces WHERE id=?", (self.space,)).fetchone()
            expected = relational.read_state(c,row)
            self.assertEqual(relational.schema_version(c),1)
        migrated = Store(self.db)
        self.assertEqual(migrated.fetch(self.owner,self.space), {"id":self.space,"name":"Legacy","rev":42,**expected})
        with migrated.db() as c:
            self.assertEqual(relational.schema_version(c),2)
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())

    def test_failed_migration_rolls_back(self):
        self.legacy(corrupt=True)
        with self.assertRaises(Problem):
            Store(self.db)
        with sqlite3.connect(self.db) as c:
            self.assertIn("state",[r[1] for r in c.execute("PRAGMA table_info(spaces)")])
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone())
            self.assertEqual(json.loads(c.execute("SELECT state FROM spaces").fetchone()[0]),self.state)

    def test_cross_space_reference_rejected_by_sql(self):
        _, task = self.legacy()
        st=Store(self.db)
        other=st.create(self.owner,"Other")["id"]
        with self.assertRaises(sqlite3.IntegrityError):
            with st.db() as c:
                c.execute("UPDATE records SET project_id=? WHERE space=? AND id=?",(other,self.space,task["id"]))
        self.assertEqual(st.fetch(self.owner,self.space)["rev"],42)
        with self.assertRaises(Problem):
            st.fetch("other.owner",self.space)

if __name__=="__main__":
    unittest.main()
