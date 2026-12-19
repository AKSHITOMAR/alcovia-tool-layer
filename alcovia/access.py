"""Who the caller is and which students they may act for. Every privacy rule lives here."""
from dataclasses import dataclass

from .errors import ToolError

ROLES = ("teen", "parent", "coach")


@dataclass(frozen=True)
class Caller:
    role: str
    id: str
    student_ids: frozenset  # the only students this caller may touch


def resolve_caller(store, caller_id, role):
    """The id must exist in the directory for that role. A link counts only if BOTH sides record it."""
    if role == "teen":
        ids = {caller_id} if caller_id in store.students else None
    elif role == "parent":
        parent = store.parents.get(caller_id)
        ids = parent and {sid for sid in parent["student_ids"]
                          if caller_id in store.students.get(sid, {}).get("parent_ids", [])}
    else:
        coach = store.coaches.get(caller_id)
        ids = coach and {sid for sid in coach["student_ids"]
                         if store.students.get(sid, {}).get("coach_id") == caller_id}
    if ids is None:
        raise ToolError("forbidden", "caller_id is not a known account for this role.")
    return Caller(role, caller_id, frozenset(ids))


def authorize_student(store, caller, student_id):
    student = store.students.get(student_id)
    if student is None:
        raise ToolError("not_found", f"No student with id {student_id}.")
    if student_id not in caller.student_ids:
        raise ToolError("forbidden", f"You are not allowed to access student {student_id}.")
    return student


def can_see_internal_faqs(caller):
    return caller.role == "coach"
