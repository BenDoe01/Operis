import unittest,tempfile
from pathlib import Path
from server import Store, Problem, new_state, apply_change

class ReferenceImportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/"test.db")
        self.store.add_user("tester","fictional-test-password")
        self.space=self.store.list("tester")[0]["id"]
        self.payload={"format":"operis-reference-1","records":[
            {"kind":"task","reference":"ACT-000001","title":"Action","status":"todo","project_ref":"DOS-000001"},
            {"kind":"project","reference":"DOS-000001","title":"Example","status":"doing"}]}
    def test_preview_import_repeat(self):
        args={"rev":0,"payload":self.payload}
        preview=self.store.import_reference("tester", self.space,args)
        self.assertEqual(preview["count"],2)
        self.assertEqual(self.store.fetch("tester",self.space)["records"],[])
        result=self.store.import_reference("tester",self.space,{**args,"confirm":True})
        self.assertEqual(len(result["records"]),2)
        p,t=result["records"]
        self.assertEqual(t["project"],p["id"]);self.assertIsNone(t["duration"])
        result2=self.store.import_reference("tester",self.space,{**args,"rev":1,"confirm":True})
        self.assertEqual(result2["count"],0);self.assertEqual(result2["rev"],1)
        with self.assertRaises(Problem):self.store.import_reference("tester",self.space,{**args,"confirm":True})
    def test_conflict_atomic(self):
        self.payload["records"][0]["project_ref"]="DOS-000099"
        with self.assertRaises(Problem):self.store.import_reference("tester",self.space,{"rev":0,"payload":self.payload,"confirm":True})
        self.assertEqual(self.store.fetch("tester",self.space)["records"],[])
    def test_calendar_title_and_project_follow_task(self):
        s=new_state()
        def create(**r):
            nonlocal s
            s=apply_change(s,{"action":"upsert","record":r})
            return s["records"][-1]
        p=create(kind="project",title="First")
        q=create(kind="project",title="Second")
        t=create(kind="task",title="Action",status="todo",project=p["id"])
        e=create(kind="event",title="Action",task=t["id"],project=p["id"],date="2027-01-05",start="09:00",end="10:00")
        s=apply_change(s,{"action":"upsert","record":{**t,"title":"Updated","project":q["id"]}})
        self.assertEqual((e["title"],e["project"]),("Updated",q["id"]))
