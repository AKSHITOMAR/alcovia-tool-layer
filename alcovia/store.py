"""Data loading, cleaning and in-memory state. Nothing here decides who may see what."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))


def norm_id(value):
    return value.strip().upper()


def parse_aware(text):
    """Parse an ISO-8601 datetime. Returns an aware datetime, or None if the offset is missing."""
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)  # raises ValueError if malformed
    return dt if dt.tzinfo else None



def parse_log_date(text):
    """Progress dates arrive as YYYY-MM-DD or DD/MM/YYYY (Indian order)."""
    text = text.strip()
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", text):
        d, m, y = text.split("/")
        return date(int(y), int(m), int(d))
    return date.fromisoformat(text)


def clean_name(name):
    name = " ".join(name.split())
    return name.title() if name == name.lower() else name


class Store:
    def __init__(self, data_dir, log_path):
        self.data_dir = Path(data_dir)
        self.log_path = Path(log_path)
        self.reset()

    def _load(self, name):
        return json.loads((self.data_dir / name).read_text(encoding="utf-8"))

    def reset(self):
        meta = self._load("meta.json")
        self.now = parse_aware(meta["now"]).astimezone(IST)
        self.students = {}
        for s in self._load("students.json"):
            self.students[s["student_id"]] = {**s, "name": clean_name(s["name"])}
        self.parents = {p["parent_id"]: p for p in self._load("parents.json")}
        self.coaches = {c["coach_id"]: c for c in self._load("coaches.json")}
        self.roadmaps = {r["student_id"]: r for r in self._load("roadmaps.json")}
        self.sessions = {}
        for s in self._load("sessions.json"):  # a row can appear twice: first wins
            if s["session_id"] not in self.sessions:
                start = parse_aware(s["start"]).astimezone(IST)
                self.sessions[s["session_id"]] = {**s, "start": start}
        self.logs = []
        for entry in self._load("progress_logs.json"):
            self.logs.append({
                "log_id": entry["log_id"],
                "student_id": norm_id(entry["student_id"]),
                "date": parse_log_date(entry["date"]),
                "text": entry["text"],
            })
        self.faqs = self._load("faqs.json")
        self.reschedules = []  # (student_id, month key) for each successful reschedule
        self.task_seq = self.feedback_seq = 0
        self.log_path.write_text("", encoding="utf-8")

    def append_action(self, action, caller, args, result):
        record = {"ts": self.now.isoformat(), "action": action, "caller_id": caller.id,
                  "role": caller.role, "args": args, "result": result}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def next_task_id(self):
        self.task_seq += 1
        return f"T-{self.task_seq:04d}"

    def next_feedback_id(self):
        self.feedback_seq += 1
        return f"FB-{self.feedback_seq:04d}"
