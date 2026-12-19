
# Alcovia tool layer

Eight tools behind `POST /tools/<name>`, plus `GET /tools` (bare JSON list: name, description, `input_schema`) and `POST /reset`.
Python 3.8+, standard library only.

```
python server.py                       # http://localhost:8000  (PORT env var to change)
python -m unittest discover -s tests   # 45 tests
```

```
Tool-level errors return HTTP 200 with `{"ok": false, ...}`; only unknown paths return 404.
Rules live in one place each: privacy in `alcovia/access.py`, reschedule rules in `tools.reschedule_session`,
argument checks from the same schema that `GET /tools` publishes.

## What I found in the data, and what I did
- **Mixed timezones.** `S007` (`...06:00Z`) is 11:30 IST today, so it is *upcoming* (now = 10:00 IST). All times are output in IST.
- **Stale status.** `S006` is "scheduled" on 15 Dec but its note and summary say it happened. Scheduled + in the past is reported as `completed` if it has a family summary, otherwise `unconfirmed`. Never upcoming.
- **Duplicate row** (`S057`): kept once. **Cancelled future session** (`S009`): not upcoming; shown only when `status` is omitted.
- **Internal notes** hold private remarks (`S012`) and a prompt injection (`S010`). `internal_note` is never returned to anyone, coaches included; the sample shape has only `summary` (= `summary_for_family`, `null` if blank). Stored text is never treated as instructions.
- **Dates and ids.** Logs use `DD/MM/YYYY` in three rows (read as day-first; they fit the surrounding months). `st003` in a log is normalised; student ids in arguments are trimmed/upper-cased. ` aarav khanna` is cleaned to `Aarav Khanna`.
- **Conflicting FAQs.** Reschedule (F002/F017) and refund (F003/F018) each exist twice; only the newest is searchable (12 h notice, 3/month, 14-day pro-rata refund). Internal FAQs (F020, F021) are coach-only.
- **ST002 roadmap** says "Build the first prototype" is done (roadmap updated 1 Dec) but a later log (L057) says it is pending. The roadmap is returned as stored plus a `warnings` entry; I do not pick a winner.
- **ST015** (joined 14 Dec) has no roadmap: `not_found`, not an empty roadmap. No logs: empty list with a note. **ST013** is paused: reads and escalations work, rescheduling is refused.
- The data itself puts `S068` on 3 Jan, inside the winter break. Left as is; it can be moved out but not to another break date.

## Decisions
- **Access** needs the link recorded on both sides (parent list and student record, coach list and student record). `role` must match the id's directory. Nothing returns phones or emails. A name filter only filters the caller's own students.
- **Errors.** `forbidden` = not your student/session. Unknown ids = `not_found` (this reveals that an id exists/doesn't, which I judged harmless). Rule refusals (notice, limit, clash, break, paused) = `invalid_request` with the reason. Missing `student_id` = `needs_clarification` if the caller has several students, else `invalid_request`. A `new_datetime` with no UTC offset = `needs_clarification`; I don't assume a timezone for a real action. Unknown arguments are rejected.
- **Reschedule** (teen, parent or coach for that student): session must be scheduled and upcoming; at least 12 h before the old start and 12 h from now for the new one; no sessions 30 Dec to 3 Jan; no overlap for the student or the mentor (message does not say whose); max 3 successful reschedules per student per calendar month (I count each action, so moving one session three times uses the quota). The 12 h on the *new* time and the mentor check are my additions.
- **FAQ search** is keyword matching with a deliberately strict cutoff (one word must appear in the question, 60% of query words overall). It returns nothing rather than a near miss, and says so.
- **Escalate/feedback** accept any non-empty text up to 2000 chars and any `reason` label. Coaches may use them too. No de-duplication.
- Each successful action is appended to `actions_log.jsonl`; refusals are not. Log and data reset on startup and on `/reset`.
