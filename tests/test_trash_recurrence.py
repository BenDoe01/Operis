import unittest
from server import new_state, apply_change, Problem

class TrashRecurrenceTests(unittest.TestCase):
    def setUp(self):
        self.s = new_state()
    def add(self, **data):
        self.s = apply_change(self.s, {"action":"upsert","record":data})
        return self.s["records"][-1]
    def test_project_group_restore(self):
        p = self.add(kind="project", title="Example")
        t = self.add(kind="task", title="Action", status="todo", project=p["id"])
        self.add(kind="event",title="Slot", project=p["id"],task=t["id"],date="2027-01-03",start="09:00",end="10:00")
        with self.assertRaises(Problem):
            apply_change(self.s, {"action":"trash","id":p["id"]})
        self.s = apply_change(self.s, {"action":"trash","id":p["id"],"confirm":True})
        self.assertTrue(all(x["archived"] for x in self.s["records"]))
        self.assertEqual(len({x["trash_group"] for x in self.s["records"]}),1)
        self.s = apply_change(self.s, {"action":"untrash","id":p["id"],"confirm":True})
        self.assertTrue(all(not x["archived"] and not x.get("trash_group") for x in self.s["records"]))
    def test_business_reference_unique_and_stable(self):
        task = self.add(kind="task",title="Action",reference="ACT-000001")
        with self.assertRaises(Problem):
            apply_change(self.s,{"action":"upsert","record":{**task,"reference":"ACT-000002"}})
        with self.assertRaises(Problem):
            apply_change(self.s,{"action":"upsert","record":{"kind":"task","title":"Other","reference":"ACT-000001"}})

    def test_suspended_project_cannot_schedule_or_recur(self):
        project = self.add(kind="project",title="Example",status="suspended")
        task = self.add(kind="task",title="Action",status="todo",project=project["id"],due="2027-01-03",repeat="weekly")
        with self.assertRaises(Problem):
            apply_change(self.s,{"action":"upsert","record":{"kind":"event","title":"Slot","project":project["id"],"task":task["id"],"date":"2027-01-03","start":"09:00","end":"10:00"}})
        self.s = apply_change(self.s,{"action":"upsert","record":{**task,"status":"done"}})
        self.assertEqual(len(self.s["records"]),2)

    def test_recurrence_does_not_inherit_actual_time_or_reference(self):
        task = self.add(kind="task",title="Action",status="todo",reference="ACT-000001",actual_minutes=45,due="2027-01-03",repeat="weekly",institutional_due="2027-01-03",followup_policy="forbidden")
        self.s = apply_change(self.s,{"action":"upsert","record":{**task,"status":"done"}})
        successor = self.s["records"][-1]
        self.assertIsNone(successor["actual_minutes"])
        self.assertEqual(successor["reference"],"")
        self.assertEqual(successor["institutional_due"],"")
        self.assertEqual(successor["followup_policy"],"unspecified")

    def test_monthly_anchor_and_duplicate(self):
        t = self.add(kind="task",title="Report",due="2027-01-31",repeat="monthly")
        self.s = apply_change(self.s,{"action":"upsert","record":{**t,"status":"done"}})
        successor = self.s["records"][-1]
        self.assertEqual(successor["due"],"2027-02-28")
        self.s = apply_change(self.s,{"action":"upsert","record":{**successor,"status":"done"}})
        self.assertEqual(self.s["records"][-1]["due"],"2027-03-31")
    def test_reuse_matching_successor(self):
        t=self.add(kind="task",title="Report",due="2027-01-01",repeat="weekly")
        match=self.add(kind="task",title="Report",due="2027-01-08",repeat="weekly")
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"status":"done"}})
        self.assertEqual(len(self.s["records"]),2)
        self.assertEqual(self.s["records"][0]["series_next"],match["id"])

if __name__=="__main__": unittest.main()
