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
        t = self.add(kind="task", title="Action", project=p["id"])
        self.add(kind="event",title="Slot", project=p["id"],task=t["id"],date="2027-01-03",start="09:00",end="10:00")
        with self.assertRaises(Problem):
            apply_change(self.s, {"action":"trash","id":p["id"]})
        self.s = apply_change(self.s, {"action":"trash","id":p["id"],"confirm":True})
        self.assertTrue(all(x["archived"] for x in self.s["records"]))
        self.assertEqual(len({x["trash_group"] for x in self.s["records"]}),1)
        self.s = apply_change(self.s, {"action":"untrash","id":p["id"],"confirm":True})
        self.assertTrue(all(not x["archived"] and not x.get("trash_group") for x in self.s["records"]))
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
