import unittest
from server import new_state, apply_change, Problem, recurrence_component, recurrence_issues, imported_state
import copy, tempfile
from pathlib import Path
from server import Store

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
    def test_distinct_series_collision_not_merged(self):
        t=self.add(kind="task",title="Report",due="2027-01-01",repeat="weekly")
        match=self.add(kind="task",title="Report",due="2027-01-08",repeat="weekly",status="done",repeat_until="2027-01-08")
        before=copy.deepcopy(self.s)
        with self.assertRaises(Problem):
            apply_change(copy.deepcopy(self.s),{"action":"upsert","record":{**t,"status":"done"}})
        self.assertEqual(self.s,before)
        self.assertNotEqual(t["series_id"],match["series_id"])

    def test_reschedule_preserves_theoretical_date_and_anchor(self):
        t=self.add(kind="task",title="Example",due="2028-01-31",repeat="monthly",status="todo")
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"due":"2028-02-04","repeat_anchor":4}})
        t=self.s["records"][0]
        self.assertEqual(t["occurrence_date"],"2028-01-31")
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"status":"done"}})
        successor=self.s["records"][-1]
        self.assertEqual(successor["due"],"2028-02-29")
        self.assertEqual(successor["series_id"],t["series_id"])
        self.assertEqual(successor["repeat_anchor"],31)
        restored=imported_state({"format":"operis-1",**self.s})
        self.assertEqual(restored["records"][-1]["occurrence_date"],"2028-02-29")
        self.assertEqual(restored["records"][-1]["series_id"],t["series_id"])

    def test_legacy_backwards_chain_and_stop_preserves_history(self):
        records=[]
        for d in ("2030-04-04","2030-04-05","2030-04-04"):
            t=self.add(kind="task",title="Fictitious recurrence",due=d,repeat="daily")
            records.append(t["id"])
        # Model legacy persisted rows without identifiers: backward link then duplicate date.
        for i,r in enumerate(self.s["records"]):
            r.pop("series_id"); r.pop("occurrence_date")
            r["repeat_interval"]=None
            if i<2: r.update(status="done",series_next=records[i+1])
        self.assertTrue(recurrence_issues(recurrence_component(self.s["records"],self.s["records"][-1])))
        before=copy.deepcopy(self.s)
        with self.assertRaises(Problem):
            apply_change(copy.deepcopy(self.s),{"action":"upsert","record":{**self.s["records"][-1],"status":"done"}})
        self.assertEqual(self.s,before)
        self.s=apply_change(self.s,{"action":"stop_series","id":records[-1],"confirm":True})
        self.assertEqual(len(self.s["records"]),3)
        self.assertEqual(self.s["records"][0]["repeat"],"daily")
        self.assertEqual(self.s["records"][-1]["repeat"],"none")
        self.assertTrue(all(r["series_stopped"] for r in self.s["records"]))
        self.s=apply_change(self.s,{"action":"upsert","record":{**self.s["records"][-1],"status":"done"}})
        self.assertEqual(len(self.s["records"]),3)

    def test_valid_legacy_chain_adopts_on_first_edit(self):
        t=self.add(kind="task",title="Example",due="2027-06-01",repeat="daily")
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"status":"done"}})
        for r in self.s["records"]:
            r.pop("series_id");r.pop("occurrence_date")
            r["repeat_interval"]=None
        t=self.s["records"][-1]
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"due":"2027-06-05","status":"done"}})
        self.assertEqual(self.s["records"][-1]["due"],"2027-06-03")
        self.assertEqual(len({r["series_id"] for r in self.s["records"]}),1)

    def test_followup_record_and_policy(self):
        task=self.add(kind="task",title="Waiting for reply",status="waiting",followup="2027-01-05",followup_policy="allowed")
        self.s=apply_change(self.s,{"action":"followup_done","id":task["id"],"next_date":"2027-01-08"})
        t=self.s["records"][0]
        self.assertEqual(t["followup"],"2027-01-08")
        self.assertEqual(t["status"],"waiting")
        self.assertTrue(t["last_followup_at"])
        self.assertEqual(len(self.s["records"]),1)
        self.assertIn("Relance enregistrée",self.s["journal"][-1]["label"])
        self.s=apply_change(self.s,{"action":"upsert","record":{**t,"followup_policy":"forbidden"}})
        with self.assertRaises(Problem):
            apply_change(self.s,{"action":"followup_done","id":task["id"]})

    def test_persistence_restart_and_collision_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.db"
            st=Store(path)
            st.add_user("tester","fictional-test-password")
            space=st.list("tester")[0]["id"]
            original=st.mutate("tester",space,{"rev":0,"action":"upsert","record":{"kind":"task","title":"Test","status":"todo","repeat":"weekly","due":"2031-02-01"}})
            first=original["records"][0]
            updated=st.mutate("tester",space,{"rev":1,"action":"upsert","record":{**first,"status":"done"}})
            second=updated["records"][-1]
            st=Store(path)
            self.assertEqual(st.fetch("tester",space),updated)
            conflict=st.mutate("tester",space,{"rev":2,"action":"upsert","record":{"kind":"task","title":"Test","status":"todo","repeat":"weekly","due":"2031-02-15"}})
            with self.assertRaises(Problem):
                st.mutate("tester",space,{"rev":3,"action":"upsert","record":{**second,"status":"done"}})
            self.assertEqual(st.fetch("tester",space),conflict)
            stopped=st.mutate("tester",space,{"rev":3,"action":"stop_series","id":first["id"],"confirm":True})
            self.assertEqual(len(stopped["records"]),3)
            self.assertTrue(stopped["records"][0]["series_stopped"])
            self.assertEqual(stopped["records"][1]["repeat"],"none")
            self.assertFalse(stopped["records"][2].get("series_stopped"))

if __name__=="__main__": unittest.main()
