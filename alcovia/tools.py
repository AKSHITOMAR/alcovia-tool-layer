"""The eight tools. Each handler gets (ctx, args) with args already schema-validated."""
from dataclasses import dataclass
from datetime import timedelta

from . import faq_search
from .access import authorize_student, can_see_internal_faqs
from .errors import ToolError
from .store import IST, norm_id, parse_aware, parse_log_date

NOTICE = timedelta(hours=12)       # FAQ F017 (newest version of the reschedule rule)
MONTHLY_RESCHEDULES = 3            # FAQ F017
MAX_TEXT = 2000


@dataclass
class Ctx:
    store: object
    caller: object

    @property
    def now(self):
        return self.store.now


# ---------- helpers ----------

def _text(value, field):
    value = value.strip()
    if not value:
        raise ToolError("invalid_request", f"{field} must not be empty.")
    if len(value) > MAX_TEXT:
        raise ToolError("invalid_request", f"{field} is longer than {MAX_TEXT} characters.")
    return value


def missing_student_id(ctx):
    """Error for a call without student_id: ask the user if it is ambiguous, otherwise it is just invalid."""
    mine = sorted(ctx.caller.student_ids)
    if len(mine) > 1:
        names = ", ".join(f"{s} ({ctx.store.students[s]['name']})" for s in mine)
        return ToolError("needs_clarification",
                         f"Which student do you mean? You can act for: {names}. Ask the user, then pass student_id.")
    return ToolError("invalid_request", "student_id is required.")


def _student(ctx, args):
    """Resolve and authorize args['student_id']."""
    return authorize_student(ctx.store, ctx.caller, norm_id(args["student_id"]))


def session_status(store, s):
    """Stored status, corrected when the sheet was not updated after the session took place."""
    if s["status"] == "scheduled" and s["start"] <= store.now:
        return "completed" if (s.get("summary_for_family") or "").strip() else "unconfirmed"
    return s["status"]


def session_view(store, s):
    return {
        "session_id": s["session_id"], "student_id": s["student_id"], "type": s["type"],
        "mentor_name": s["mentor_name"], "start": s["start"].isoformat(),
        "duration_min": s["duration_min"], "status": session_status(store, s),
        "summary": (s.get("summary_for_family") or "").strip() or None,  # never internal_note
    }


def _roadmap_warnings(store, roadmap):
    """A progress log newer than the roadmap that quotes a milestone the roadmap calls done."""
    updated = parse_log_date(roadmap["updated_at"])
    done = {m["title"]: m for g in roadmap["goals"] for m in g["milestones"] if m["status"] == "done"}
    warnings = []
    for log in store.logs:
        if log["student_id"] != roadmap["student_id"] or log["date"] <= updated:
            continue
        for title in done:
            if f"'{title}'" in log["text"]:
                warnings.append(
                    f"Progress log {log['log_id']} ({log['date']}) mentions milestone '{title}' as still open, "
                    f"but the roadmap (last updated {roadmap['updated_at']}) marks it done. "
                    "Do not state its status as fact; suggest checking with the coach.")
    return warnings


# ---------- read tools ----------

def list_students(ctx, args):
    query = (args.get("name") or "").split()
    out = []
    for sid in sorted(ctx.caller.student_ids):
        s = ctx.store.students[sid]
        if all(part.lower() in s["name"].lower() for part in query):
            out.append({"student_id": sid, "name": s["name"], "grade": s["grade"],
                        "coach_id": s["coach_id"], "status": s["status"]})
    return {"students": out}


def get_roadmap(ctx, args):
    student = _student(ctx, args)
    roadmap = ctx.store.roadmaps.get(student["student_id"])
    if roadmap is None:
        raise ToolError("not_found", f"{student['student_id']} has no roadmap yet "
                                     f"(joined {student['joined_on']}). Do not invent one.")
    data = {"student_id": roadmap["student_id"], "updated_at": roadmap["updated_at"], "goals": roadmap["goals"]}
    warnings = _roadmap_warnings(ctx.store, roadmap)
    if warnings:
        data["warnings"] = warnings
    return data


def list_sessions(ctx, args):
    student = _student(ctx, args)
    which, now = args.get("status"), ctx.now
    rows = [s for s in ctx.store.sessions.values() if s["student_id"] == student["student_id"]]
    if which == "upcoming":
        rows = [s for s in rows if s["status"] == "scheduled" and s["start"] > now]
    elif which == "past":
        rows = [s for s in rows if s["start"] <= now]
    rows.sort(key=lambda s: s["start"])
    return {"sessions": [session_view(ctx.store, s) for s in rows]}


def get_progress(ctx, args):
    student = _student(ctx, args)
    try:
        start = parse_log_date(args["from"]) if "from" in args else None
        end = parse_log_date(args["to"]) if "to" in args else None
    except ValueError:
        raise ToolError("invalid_request", "from/to must be real dates in YYYY-MM-DD format.")
    if start and end and start > end:
        raise ToolError("invalid_request", "'from' is after 'to'.")
    rows = [l for l in ctx.store.logs if l["student_id"] == student["student_id"]
            and (not start or l["date"] >= start) and (not end or l["date"] <= end)]
    rows.sort(key=lambda l: (l["date"], l["log_id"]))
    data = {"entries": [{"log_id": l["log_id"], "student_id": l["student_id"],
                         "date": l["date"].isoformat(), "text": l["text"]} for l in rows]}
    if not rows:
        data["note"] = "No progress entries exist for this student in that range."
    return data


def search_faqs(ctx, args):
    pool = [f for f in ctx.store.faqs if f["audience"] == "all" or can_see_internal_faqs(ctx.caller)]
    hits = faq_search.search(pool, _text(args["query"], "query"))
    data = {"results": [{"faq_id": f["faq_id"], "question": f["question"], "answer": f["answer"],
                         "updated_at": f["updated_at"]} for f in hits]}
    if not hits:
        data["note"] = ("No FAQ answers this. Do not guess; tell the user you don't have that "
                        "information and offer escalate_to_coach.")
    return data


# ---------- action tools ----------

def reschedule_session(ctx, args):
    store, now = ctx.store, ctx.now
    session = store.sessions.get(norm_id(args["session_id"]))
    if session is None:
        raise ToolError("not_found", f"No session with id {args['session_id']}.")
    student = authorize_student(store, ctx.caller, session["student_id"])
    sid = student["student_id"]

    if student["status"] != "active":
        raise ToolError("invalid_request", f"{sid} is paused; sessions cannot be moved.")
    if session_status(store, session) != "scheduled":
        raise ToolError("invalid_request", "Only an upcoming scheduled session can be moved "
                                           f"(this one is {session_status(store, session)}).")
    if session["start"] - now < NOTICE:
        raise ToolError("invalid_request", "Sessions need at least 12 hours' notice to be moved.")

    try:
        new = parse_aware(args["new_datetime"])
    except ValueError:
        raise ToolError("invalid_request", "new_datetime is not a valid ISO 8601 datetime.")
    if new is None:
        raise ToolError("needs_clarification", "new_datetime has no UTC offset. Ask the user for the exact "
                                               "time and pass it like 2026-12-28T17:30:00+05:30.")
    new = new.astimezone(IST)
    if new == session["start"]:
        raise ToolError("invalid_request", "That is already the session's time.")
    if new - now < NOTICE:
        raise ToolError("invalid_request", "The new time must be at least 12 hours from now.")
    if (new.month, new.day) >= (12, 30) or (new.month, new.day) <= (1, 3):
        raise ToolError("invalid_request", "There are no sessions from 30 December to 3 January.")

    end = new + timedelta(minutes=session["duration_min"])
    for other in store.sessions.values():
        if other is session or other["status"] != "scheduled":
            continue
        if other["student_id"] != sid and other["mentor_id"] != session["mentor_id"]:
            continue
        if new < other["start"] + timedelta(minutes=other["duration_min"]) and other["start"] < end:
            who = "The student already has a session" if other["student_id"] == sid else "The mentor is busy"
            raise ToolError("invalid_request", f"{who} at that time. Ask for another time.")

    month = (now.year, now.month)
    if sum(1 for r in store.reschedules if r == (sid, month)) >= MONTHLY_RESCHEDULES:
        raise ToolError("invalid_request", f"{sid} has already used {MONTHLY_RESCHEDULES} reschedules this month.")

    old_start = session["start"]
    session["start"] = new
    store.reschedules.append((sid, month))
    result = session_view(store, session)
    store.append_action("reschedule_session", ctx.caller, {**args, "from": old_start.isoformat()}, result)
    return {"session": result}


def escalate_to_coach(ctx, args):
    student = _student(ctx, args)
    reason, summary = _text(args["reason"], "reason"), _text(args["summary"], "summary")
    task = {"task_id": ctx.store.next_task_id(), "student_id": student["student_id"],
            "coach_id": student["coach_id"], "reason": reason}
    ctx.store.append_action("escalate_to_coach", ctx.caller, {**args, "summary": summary}, task)
    return {"task": task}


def log_feedback(ctx, args):
    student = _student(ctx, args)
    text = _text(args["text"], "text")
    item = {"feedback_id": ctx.store.next_feedback_id(), "student_id": student["student_id"]}
    ctx.store.append_action("log_feedback", ctx.caller, {**args, "text": text}, item)
    return {"feedback": item}
