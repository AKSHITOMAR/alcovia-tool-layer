"""Tool catalogue: the text a model reads (GET /tools) and the schema used to validate calls."""
from . import tools

ERRORS = (" Errors: forbidden = the caller may not act for that student/session (do not retry with other ids); "
          "not_found = no such record; invalid_request = bad or disallowed input, the message says why and "
          "nothing changed; needs_clarification = ask the user and call again.")
STUDENT_ID = {"type": "string", "description": "Student id such as ST001. Use list_students to find it."}


def _schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}

TOOLS = [
    {"name": "list_students", "handler": tools.list_students,
     "description": "List the students the current user is allowed to act for (a teen sees only themselves, a "
                    "parent their children, a coach their assigned students), with student_id, grade, coach_id and "
                    "status. Call this first whenever you need a student_id, or to resolve a name the user mentions. "
                    "An empty list means nobody matches; the user cannot access anyone else through this tool." + ERRORS,
     "schema": _schema({"name": {"type": "string", "description": "Optional. Case-insensitive part of the name, "
                                                                  "e.g. 'aarav'."}})},
    {"name": "get_roadmap", "handler": tools.get_roadmap,
     "description": "Get a student's roadmap: goals, each with milestones (status done / in_progress / not_started, "
                    "due_date). Use for 'what is left', 'how far along', 'what is due next'. Report updated_at, since "
                    "statuses are only as fresh as that date. If a 'warnings' list is present, the data conflicts with "
                    "newer progress logs: tell the user instead of stating the status as fact. not_found means the "
                    "student has no roadmap yet." + ERRORS,
     "schema": _schema({"student_id": STUDENT_ID}, ["student_id"])},
    {"name": "list_sessions", "handler": tools.list_sessions,
     "description": "List a student's mentor sessions sorted by start time, earliest first, with session_id, mentor, "
                    "start (India time), duration, status and a family-safe summary (null if none). Use "
                    "status='upcoming' for the next sessions (only future, still-scheduled ones), 'past' for sessions "
                    "that already started, or omit it for everything, including cancelled ones. You need the "
                    "session_id from here before calling reschedule_session." + ERRORS,
     "schema": _schema({"student_id": STUDENT_ID,
                        "status": {"type": "string", "enum": ["upcoming", "past"],
                                   "description": "Optional. Omit to get all sessions."}}, ["student_id"])},
    {"name": "get_progress", "handler": tools.get_progress,
     "description": "Get dated progress-log entries for a student, earliest first. Use for 'how is X doing', "
                    "'what happened last month'. 'from' and 'to' are optional inclusive dates (YYYY-MM-DD). An empty "
                    "entries list means nothing was logged in that range; say so rather than guessing." + ERRORS,
     "schema": _schema({"student_id": STUDENT_ID,
                        "from": {**DATE, "description": "Optional. First day to include, YYYY-MM-DD."},
                        "to": {**DATE, "description": "Optional. Last day to include, YYYY-MM-DD."}}, ["student_id"])},
    {"name": "search_faqs", "handler": tools.search_faqs,
     "description": "Search the program FAQs (policies, fees, refunds, rescheduling rules, workshops, support hours). "
                    "Use for general program questions, not for one student's data. Pass the question in plain words. "
                    "Answer only from the returned entries and mention updated_at when it matters. If results are "
                    "empty, tell the user you do not know and offer escalate_to_coach; never answer from memory." + ERRORS,
     "schema": _schema({"query": {"type": "string", "description": "The question in plain words."}}, ["query"])},
    {"name": "reschedule_session", "handler": tools.reschedule_session,
     "description": "ACTION, changes a real session. Move one upcoming session to a new time. Only call after the "
                    "user has given an exact date and time and clearly asked to move it; get session_id from "
                    "list_sessions. Rules: at least 12 hours' notice (for the old and new time), max 3 reschedules per "
                    "student per month, no sessions 30 Dec to 3 Jan, no clashes. Refusals return invalid_request with "
                    "the reason and nothing changes; relay the reason and do not retry with tweaked times unless the "
                    "user asks. Success returns the updated session." + ERRORS,
     "schema": _schema({"session_id": {"type": "string", "description": "Session id such as S005."},
                        "new_datetime": {"type": "string", "description": "ISO 8601 with UTC offset, e.g. "
                                                                          "2026-12-28T17:30:00+05:30 (India is +05:30)."}},
                       ["session_id", "new_datetime"])},
    {"name": "escalate_to_coach", "handler": tools.escalate_to_coach,
     "description": "ACTION. Create a task for the student's coach when something needs a human: a request you cannot "
                    "do yourself (change mentor, pause the program, payments), a concern, or a question the FAQs do "
                    "not answer. Does not message anyone directly. Write the summary so the coach can act without "
                    "asking again, using only what the user said. Returns the task with the coach_id it went to." + ERRORS,
     "schema": _schema({"student_id": STUDENT_ID,
                        "reason": {"type": "string", "description": "Short snake_case label, e.g. mentor_change, "
                                                                    "schedule_conflict, concern, payment_query, other."},
                        "summary": {"type": "string", "description": "What the user asked or reported, in a few sentences."}},
                       ["student_id", "reason", "summary"])},
    {"name": "log_feedback", "handler": tools.log_feedback,
     "description": "ACTION. Record feedback or a complaint about the program, a session or a mentor, in the user's "
                    "own words, for the Alcovia team. Use only when the user wants to give feedback; for something "
                    "that needs a reply or a decision use escalate_to_coach instead." + ERRORS,
     "schema": _schema({"student_id": STUDENT_ID,
                        "text": {"type": "string", "description": "The feedback, as the user said it."}},
                       ["student_id", "text"])},
]
BY_NAME = {t["name"]: t for t in TOOLS}


def describe():
    return [{"name": t["name"], "description": t["description"], "input_schema": t["schema"],
             "parameters": t["schema"]} for t in TOOLS]
