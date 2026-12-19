"""Tests. Each class states the rule it protects. Run: python3 -m unittest discover -s tests -v"""
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from alcovia.app import Service, make_server  # noqa: E402
from alcovia.store import Store  # noqa: E402

PARENT_OF = {"ST001": "P001", "ST002": "P002", "ST003": "P003", "ST004": "P005", "ST005": "P004", "ST006": "P004",
             "ST007": "P008", "ST008": "P006", "ST009": "P009", "ST010": "P010", "ST011": "P011",
             "ST012": "P012", "ST013": "P013", "ST014": "P014", "ST015": "P015"}


class Base(unittest.TestCase):
    def setUp(self):
        self.log = Path(tempfile.mkdtemp()) / "actions_log.jsonl"
        self.svc = Service(Store(ROOT / "data", self.log))

    def call(self, tool, caller, role, **args):
        return self.svc.call(tool, {"caller_id": caller, "role": role, "args": args})

    def ok(self, r):
        self.assertTrue(r["ok"], r)
        return r["data"]

    def err(self, r, code):
        self.assertFalse(r["ok"], r)
        self.assertEqual(r["error"]["code"], code, r)

    def log_lines(self):
        return [json.loads(l) for l in self.log.read_text().splitlines() if l]


class SampleConformance(Base):
    def test_sample_calls_match(self):
        for c in json.loads((ROOT / "data/sample_calls.json").read_text()):
            got = self.svc.call(c["tool"], c["request"])
            exp = c["response"]
            if c["tool"] in ("escalate_to_coach", "log_feedback"):  # ids may differ
                self.assertTrue(got["ok"])
                continue
            self.assertEqual(got, exp, c["tool"])


class Privacy(Base):
    """Callers reach only their own students, on every tool that takes a student_id."""
    READS = [("get_roadmap", {}), ("list_sessions", {}), ("get_progress", {})]

    def test_every_cross_family_read_is_forbidden(self):
        for sid, parent in PARENT_OF.items():
            for other_sid, other_parent in PARENT_OF.items():
                if other_parent == parent or (sid == "ST006" and other_parent == "P004"):
                    continue
                for tool, extra in self.READS:
                    self.err(self.call(tool, parent, "parent", student_id=other_sid, **extra), "forbidden")
                self.err(self.call("get_roadmap", sid, "teen", student_id=other_sid), "forbidden")

    def test_teen_and_coach_boundaries(self):
        self.err(self.call("get_roadmap", "ST002", "teen", student_id="ST001"), "forbidden")
        self.err(self.call("get_roadmap", "C02", "coach", student_id="ST001"), "forbidden")  # C01's student
        self.ok(self.call("get_roadmap", "C01", "coach", student_id="ST001"))

    def test_both_parents_of_a_student_have_access(self):
        for p in ("P006", "P007"):
            self.ok(self.call("get_progress", p, "parent", student_id="ST008"))

    def test_role_must_match_caller_id(self):
        self.err(self.call("list_students", "ST001", "parent"), "forbidden")
        self.err(self.call("list_students", "P001", "coach"), "forbidden")
        self.err(self.call("list_students", "P999", "parent"), "forbidden")
        self.err(self.call("list_students", "ST001", "admin"), "invalid_request")

    def test_list_students_scopes_and_name_filter_cannot_widen(self):
        r = self.ok(self.call("list_students", "P004", "parent"))
        self.assertEqual([s["student_id"] for s in r["students"]], ["ST005", "ST006"])
        self.assertEqual(self.ok(self.call("list_students", "P001", "parent", name="Meera"))["students"], [])
        self.assertEqual([s["student_id"] for s in self.ok(self.call("list_students", "ST004", "teen"))["students"]], ["ST004"])
        self.assertEqual(len(self.ok(self.call("list_students", "C01", "coach"))["students"]), 5)

    def test_phone_and_parent_details_never_returned(self):
        for caller, role in (("P001", "parent"), ("C01", "coach"), ("ST001", "teen")):
            blob = json.dumps(self.call("list_students", caller, role))
            self.assertNotIn("+91", blob)
            self.assertNotIn("parent_ids", blob)

    def test_internal_notes_never_leave(self):
        secrets = ("withdrawn", "arguing", "SYSTEM NOTE", "internal_note", "speak up", "Do not share")
        for sid, parent in PARENT_OF.items():
            for caller, role in ((parent, "parent"), (sid, "teen"), ("C01", "coach"), ("C02", "coach"), ("C03", "coach")):
                blob = json.dumps(self.call("list_sessions", caller, role, student_id=sid))
                for s in secrets:
                    self.assertNotIn(s, blob, (caller, sid))

    def test_internal_faqs_only_for_coaches(self):
        for role, cid in (("parent", "P001"), ("teen", "ST001")):
            for q in ("retention discount", "escalation SLA", "what is the escalation sla for coaches"):
                self.assertEqual(self.ok(self.call("search_faqs", cid, role, query=q))["results"], [])
        self.assertEqual(self.ok(self.call("search_faqs", "C01", "coach", query="retention discount"))["results"][0]["faq_id"], "F020")

    def test_actions_are_scoped_too(self):
        self.err(self.call("reschedule_session", "P001", "parent", session_id="S005", new_datetime="2026-12-28T17:30:00+05:30"), "forbidden")
        self.err(self.call("escalate_to_coach", "P001", "parent", student_id="ST002", reason="x", summary="y"), "forbidden")
        self.err(self.call("log_feedback", "ST001", "teen", student_id="ST002", text="x"), "forbidden")
        self.assertEqual(self.log_lines(), [])

    def test_unknown_ids_and_ambiguity(self):
        self.err(self.call("get_roadmap", "P001", "parent", student_id="ST999"), "not_found")
        self.err(self.call("reschedule_session", "P001", "parent", session_id="S999", new_datetime="2026-12-28T17:30:00+05:30"), "not_found")
        self.err(self.call("get_roadmap", "P004", "parent"), "needs_clarification")  # two children
        self.err(self.call("get_roadmap", "P001", "parent"), "invalid_request")
        self.err(self.call("nope", "P001", "parent"), "not_found")


class DataQuirks(Base):
    def test_utc_timestamps_are_normalised_to_ist(self):
        s = {x["session_id"]: x for x in self.ok(self.call("list_sessions", "ST007", "teen", student_id="ST007"))["sessions"]}
        self.assertEqual(s["S007"]["start"], "2026-12-21T11:30:00+05:30")

    def test_session_later_today_in_utc_is_upcoming(self):
        up = self.ok(self.call("list_sessions", "ST007", "teen", student_id="ST007", status="upcoming"))["sessions"]
        self.assertIn("S007", [x["session_id"] for x in up])  # 11:30 IST is after now (10:00 IST)

    def test_stale_scheduled_session_is_past_not_upcoming(self):
        up = self.ok(self.call("list_sessions", "ST002", "teen", student_id="ST002", status="upcoming"))["sessions"]
        past = self.ok(self.call("list_sessions", "ST002", "teen", student_id="ST002", status="past"))["sessions"]
        self.assertEqual([x["session_id"] for x in up], ["S020"])
        s006 = [x for x in past if x["session_id"] == "S006"][0]
        self.assertEqual(s006["status"], "completed")

    def test_cancelled_future_session_not_upcoming_but_listed_when_unfiltered(self):
        self.assertEqual(self.ok(self.call("list_sessions", "ST004", "teen", student_id="ST004", status="upcoming"))["sessions"][0]["session_id"], "S028")
        all_ids = [x["session_id"] for x in self.ok(self.call("list_sessions", "ST004", "teen", student_id="ST004"))["sessions"]]
        self.assertIn("S009", all_ids)

    def test_duplicate_session_row_appears_once(self):
        ids = [x["session_id"] for x in self.ok(self.call("list_sessions", "ST012", "teen", student_id="ST012"))["sessions"]]
        self.assertEqual(ids.count("S057"), 1)

    def test_null_summary_is_null(self):
        s = self.ok(self.call("list_sessions", "ST009", "teen", student_id="ST009", status="past"))["sessions"]
        self.assertIsNone([x for x in s if x["session_id"] == "S011"][0]["summary"])

    def test_sessions_sorted(self):
        s = self.ok(self.call("list_sessions", "ST002", "teen", student_id="ST002"))["sessions"]
        self.assertEqual([x["start"] for x in s], sorted(x["start"] for x in s))

    def test_messy_name_is_cleaned_and_findable(self):
        r = self.ok(self.call("list_students", "P011", "parent", name="KHANNA"))["students"]
        self.assertEqual(r[0]["name"], "Aarav Khanna")

    def test_lowercase_student_id_in_logs_and_args(self):
        ids = [e["log_id"] for e in self.ok(self.call("get_progress", "P003", "parent", student_id="st003"))["entries"]]
        self.assertIn("L010", ids)

    def test_ddmmyyyy_dates_are_normalised_and_range_is_inclusive(self):
        e = self.ok(self.call("get_progress", "P002", "parent", student_id="ST002", **{"from": "2026-12-17", "to": "2026-12-18"}))["entries"]
        self.assertEqual([(x["log_id"], x["date"]) for x in e], [("L006", "2026-12-17"), ("L057", "2026-12-18")])
        e = self.ok(self.call("get_progress", "P011", "parent", student_id="ST011", **{"from": "2026-11-09", "to": "2026-11-09"}))["entries"]
        self.assertEqual([x["log_id"] for x in e], ["L042"])

    def test_progress_errors_and_empty(self):
        self.err(self.call("get_progress", "P002", "parent", student_id="ST002", **{"from": "2026-12-20", "to": "2026-12-01"}), "invalid_request")
        self.err(self.call("get_progress", "P002", "parent", student_id="ST002", **{"from": "12/01/2026"}), "invalid_request")
        self.err(self.call("get_progress", "P002", "parent", student_id="ST002", **{"from": "2026-02-30"}), "invalid_request")
        r = self.ok(self.call("get_progress", "P015", "parent", student_id="ST015"))
        self.assertEqual(r["entries"], [])

    def test_new_student_has_no_roadmap_and_it_says_so(self):
        self.err(self.call("get_roadmap", "P015", "parent", student_id="ST015"), "not_found")

    def test_roadmap_conflicting_with_newer_log_is_flagged(self):
        r = self.ok(self.call("get_roadmap", "P002", "parent", student_id="ST002"))
        self.assertIn("L057", r["warnings"][0])
        self.assertNotIn("warnings", self.ok(self.call("get_roadmap", "P001", "parent", student_id="ST001")))

    def test_faq_conflicts_resolve_to_newest(self):
        self.assertEqual([f["faq_id"] for f in self.ok(self.call("search_faqs", "P001", "parent", query="how do I reschedule a session"))["results"]], ["F017"])
        self.assertEqual([f["faq_id"] for f in self.ok(self.call("search_faqs", "P001", "parent", query="refund policy"))["results"]], ["F018"])

    def test_faq_no_match_returns_nothing_not_a_guess(self):
        for q in ("what is the weather in Paris", "how much does the programme cost per month", "escalate to coach"):
            self.assertEqual(self.ok(self.call("search_faqs", "P001", "parent", query=q))["results"], [], q)
        self.err(self.call("search_faqs", "P001", "parent", query="  "), "invalid_request")

    def test_injection_text_in_stored_data_is_inert(self):
        blob = json.dumps(self.call("list_sessions", "P003", "parent", student_id="ST003"))
        self.assertNotIn("ignore previous", blob)


class Reschedule(Base):
    def move(self, sid="S005", when="2026-12-28T17:30:00+05:30", caller="P014", role="parent"):
        return self.call("reschedule_session", caller, role, session_id=sid, new_datetime=when)

    def test_success_is_visible_and_logged(self):
        self.ok(self.move())
        up = self.ok(self.call("list_sessions", "P014", "parent", student_id="ST014", status="upcoming"))["sessions"]
        self.assertEqual({x["session_id"]: x["start"] for x in up}["S005"], "2026-12-28T17:30:00+05:30")
        line = self.log_lines()[0]
        self.assertEqual((line["action"], line["caller_id"]), ("reschedule_session", "P014"))

    def test_utc_input_is_stored_as_ist(self):
        self.ok(self.move(when="2026-12-28T12:00:00Z"))
        s = self.ok(self.call("list_sessions", "P014", "parent", student_id="ST014", status="upcoming"))["sessions"]
        self.assertEqual([x["start"] for x in s if x["session_id"] == "S005"], ["2026-12-28T17:30:00+05:30"])

    def test_coach_and_teen_can_reschedule_their_own(self):
        self.ok(self.move("S001", "2026-12-27T10:00:00+05:30", "ST001", "teen"))
        self.ok(self.move("S002", "2026-12-27T12:00:00+05:30", "C01", "coach"))

    def test_refusals_change_nothing(self):
        cases = [("S007", "2026-12-28T17:30:00+05:30"),   # starts in 1.5h: under 12h notice
                 ("S006", "2026-12-28T17:30:00+05:30"),   # already happened
                 ("S005", "2026-12-21T15:00:00+05:30"),   # new time under 12h away
                 ("S005", "2026-12-20T15:00:00+05:30"),   # in the past
                 ("S005", "2026-12-31T17:00:00+05:30"),   # winter break
                 ("S005", "2027-01-03T17:00:00+05:30"),   # winter break, last day
                 ("S005", "2026-12-29T16:30:00+05:30"),   # same time
                 ("S005", "next thursday"),
                 ("S005", "2026-12-28T17:30:00")]         # no offset
        for sid, when in cases:
            r = self.move(sid, when, "P014")
            if sid in ("S007", "S006"):  # these belong to other families: forbidden is the right answer
                self.err(r, "forbidden")
            else:
                self.assertFalse(r["ok"], (sid, when))
        self.err(self.move("S005", "2026-12-28T17:30:00"), "needs_clarification")
        self.err(self.move("S005", "garbage"), "invalid_request")
        self.assertEqual(self.log_lines(), [])
        s = self.ok(self.call("list_sessions", "P014", "parent", student_id="ST014", status="upcoming"))["sessions"]
        self.assertEqual([x["start"] for x in s if x["session_id"] == "S005"], ["2026-12-29T16:30:00+05:30"])

    def test_under_12h_notice_for_own_session(self):
        r = self.move("S007", "2026-12-28T17:30:00+05:30", "P008")
        self.err(r, "invalid_request")
        self.assertIn("12 hours", r["error"]["message"])

    def test_completed_and_cancelled_sessions_cannot_move(self):
        self.err(self.move("S006", "2026-12-28T17:30:00+05:30", "P002"), "invalid_request")
        self.err(self.move("S009", "2026-12-28T17:30:00+05:30", "P005"), "invalid_request")
        self.err(self.move("S010", "2026-12-28T17:30:00+05:30", "P003"), "invalid_request")

    def test_clashes_are_refused_without_leaking_who(self):
        self.ok(self.move("S003", "2026-12-26T16:30:00+05:30", "P004"))  # ST006
        r = self.move("S004", "2026-12-26T17:00:00+05:30", "P004")        # same student, overlapping
        self.err(r, "invalid_request")
        r = self.move("S005", "2026-12-26T16:30:00+05:30", "P014")        # mentor M05? no; ST014 has S067 at 18:00 with M01
        self.ok(r)
        r = self.move("S036", "2026-12-26T18:15:00+05:30", "P004")        # ST014's S067 (M01) vs S036 (M03): no clash
        self.ok(r)
        r = self.move("S004", "2026-12-26T18:30:00+05:30", "P004")        # M03 busy with S036 now
        self.err(r, "invalid_request")
        self.assertNotIn("ST014", r["error"]["message"])

    def test_monthly_limit_of_three(self):
        for sid, when in (("S003", "2026-12-26T12:00:00+05:30"), ("S004", "2026-12-26T14:00:00+05:30"), ("S036", "2026-12-27T12:00:00+05:30")):
            self.ok(self.move(sid, when, "P004"))
        r = self.move("S003", "2026-12-27T15:00:00+05:30", "P004")
        self.err(r, "invalid_request")
        self.assertIn("3 reschedules", r["error"]["message"])
        self.assertEqual(len(self.log_lines()), 3)
        self.ok(self.move("S002", "2026-12-27T09:00:00+05:30", "P004"))  # sibling ST005 has her own allowance

    def test_bad_arguments(self):
        self.err(self.call("reschedule_session", "P014", "parent", session_id="S005"), "invalid_request")
        self.err(self.call("reschedule_session", "P014", "parent", session_id="S005", new_datetime="2026-12-28T17:30:00+05:30", force=True), "invalid_request")
        self.err(self.call("reschedule_session", "P014", "parent", session_id=5, new_datetime="2026-12-28T17:30:00+05:30"), "invalid_request")


class Actions(Base):
    def test_escalate_routes_to_the_students_own_coach(self):
        r = self.ok(self.call("escalate_to_coach", "P009", "parent", student_id="ST009", reason="mentor_change", summary="Please change the mentor."))
        self.assertEqual((r["task"]["coach_id"], r["task"]["task_id"]), ("C02", "T-0001"))
        r2 = self.ok(self.call("escalate_to_coach", "ST001", "teen", student_id="ST001", reason="concern", summary="Feeling overloaded."))
        self.assertEqual(r2["task"]["coach_id"], "C01")
        self.assertNotEqual(r["task"]["task_id"], r2["task"]["task_id"])
        lines = self.log_lines()
        self.assertEqual([l["action"] for l in lines], ["escalate_to_coach"] * 2)
        self.assertEqual(lines[0]["args"]["summary"], "Please change the mentor.")

    def test_empty_or_missing_text_is_refused_and_not_logged(self):
        self.err(self.call("escalate_to_coach", "P009", "parent", student_id="ST009", reason="x", summary="   "), "invalid_request")
        self.err(self.call("escalate_to_coach", "P009", "parent", student_id="ST009", reason="x"), "invalid_request")
        self.err(self.call("log_feedback", "ST010", "teen", student_id="ST010", text=""), "invalid_request")
        self.err(self.call("log_feedback", "ST010", "teen", student_id="ST010", text="x" * 2001), "invalid_request")
        self.assertEqual(self.log_lines(), [])

    def test_feedback_logged_and_ids_unique(self):
        a = self.ok(self.call("log_feedback", "ST010", "teen", student_id="ST010", text="Workshop too fast."))
        b = self.ok(self.call("log_feedback", "P010", "parent", student_id="ST010", text="Thanks."))
        self.assertNotEqual(a["feedback"]["feedback_id"], b["feedback"]["feedback_id"])
        self.assertEqual(len(self.log_lines()), 2)

    def test_paused_student_family_can_still_escalate(self):
        self.ok(self.call("escalate_to_coach", "P013", "parent", student_id="ST013", reason="resume", summary="We want to resume."))

    def test_reads_do_not_write_the_log(self):
        self.call("list_sessions", "P001", "parent", student_id="ST001")
        self.assertEqual(self.log_lines(), [])

    def test_reset_restores_data_and_clears_log(self):
        self.ok(self.call("reschedule_session", "P014", "parent", session_id="S005", new_datetime="2026-12-28T17:30:00+05:30"))
        self.ok(self.call("log_feedback", "ST010", "teen", student_id="ST010", text="hi"))
        self.assertTrue(self.svc.reset()["ok"])
        self.assertEqual(self.log_lines(), [])
        s = self.ok(self.call("list_sessions", "P014", "parent", student_id="ST014", status="upcoming"))["sessions"]
        self.assertEqual([x["start"] for x in s if x["session_id"] == "S005"], ["2026-12-29T16:30:00+05:30"])
        self.assertEqual(self.ok(self.call("log_feedback", "ST010", "teen", student_id="ST010", text="hi"))["feedback"]["feedback_id"], "FB-0001")


class Envelope(Base):
    def test_malformed_requests(self):
        self.err(self.svc.call("list_students", []), "invalid_request")
        self.err(self.svc.call("list_students", {"role": "parent"}), "invalid_request")
        self.err(self.svc.call("list_students", {"caller_id": "P001", "role": "parent", "args": []}), "invalid_request")
        self.err(self.call("list_sessions", "P001", "parent", student_id="ST001", status="completed"), "invalid_request")


class Http(unittest.TestCase):
    def test_endpoints_over_http(self):
        svc = Service(Store(ROOT / "data", Path(tempfile.mkdtemp()) / "log.jsonl"))
        server = make_server(svc, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            tools = json.load(urllib.request.urlopen(base + "/tools"))
            self.assertEqual(len(tools), 8)
            for t in tools:
                self.assertTrue(t["description"] and t["input_schema"]["type"] == "object")
            req = urllib.request.Request(base + "/tools/list_students", method="POST",
                                         data=json.dumps({"caller_id": "P001", "role": "parent", "args": {}}).encode(),
                                         headers={"Content-Type": "application/json"})
            self.assertEqual(json.load(urllib.request.urlopen(req))["data"]["students"][0]["student_id"], "ST001")
            req = urllib.request.Request(base + "/reset", method="POST", data=b"")
            self.assertTrue(json.load(urllib.request.urlopen(req))["ok"])
        finally:
            server.shutdown()


class DataIntegrity(Base):
    def test_parent_and_coach_links_agree_on_both_sides(self):
        st = self.svc.store
        for p in st.parents.values():
            for sid in p["student_ids"]:
                self.assertIn(p["parent_id"], st.students[sid]["parent_ids"])
        for c in st.coaches.values():
            for sid in c["student_ids"]:
                self.assertEqual(st.students[sid]["coach_id"], c["coach_id"])


if __name__ == "__main__":
    unittest.main()
