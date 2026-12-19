# Alcovia Tool Layer

A lightweight, API-based tool layer for Alcovia, built using **Python 3.8+ and the standard library only**.

The service exposes eight tools through HTTP endpoints, with centralized validation, role-based access control, data handling, and business-rule enforcement.

## Features

- **8 API tools** exposed through a common HTTP interface.
- **Tool discovery** through a `GET /tools` endpoint.
- **Role-based authorization** for students, parents, and coaches.
- **Input validation** using the same schemas published by the discovery endpoint.
- **Session management** with scheduling and rescheduling constraints.
- **FAQ search** with keyword-based relevance filtering.
- **Action logging** for successful operations.
- **Data reset** support for repeatable testing.

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.8+ |
| HTTP Server | Python standard library |
| Data Storage | JSON files |
| Validation | Schema-based validation |
| Testing | unittest |

No external Python dependencies are required.

## Getting Started

### Prerequisites

- Python 3.8 or later
- Git (optional)

### Run the server

Clone the repository:

```bash
git clone https://github.com/AKSHITOMAR/alcovia-tool-layer.git
cd alcovia-tool-layer
```

Start the server:

```bash
python server.py
```

The service starts at:

`http://localhost:8000`

To use a different port:

```powershell
$env:PORT=9000
python server.py
```

### Run tests

```bash
python -m unittest discover -s tests
```

**Test coverage:** 45 unit tests.

## API Overview

| Method | Endpoint | Description |
|---|---|---|
| GET | `/tools` | Returns the available tools and their input schemas. |
| POST | `/tools/<name>` | Executes the specified tool. |
| POST | `/reset` | Resets the service data and action log. |

### Response Handling

Tool-level errors return HTTP 200 with a structured response:

```json
{
  "ok": false,
  "error": "invalid_request",
  "message": "Reason for rejection"
}
```

Unknown HTTP paths return 404.

## Key Engineering Decisions

### 1. Access Control and Privacy

Authorization is centralized in `alcovia/access.py`.

- Access requires matching relationships in both the caller's record and the associated student record.
- Caller roles must match their corresponding directory entries.
- Parents and coaches can access only their linked students.
- Name-based filtering is restricted to the caller's own students.
- Phone numbers, email addresses, and internal notes are never exposed through tool responses.

Stored text is treated strictly as data, never as executable instructions.

### 2. Session Rescheduling

Rescheduling rules are centralized in `reschedule_session` inside `alcovia/tools.py`.

A reschedule must satisfy the following conditions:

- The session must be scheduled and upcoming.
- At least 12 hours must remain before its original start time.
- The proposed time must be at least 12 hours in the future.
- Sessions cannot be moved into the winter break (30 December–3 January).
- Neither the student nor the mentor can have an overlapping session.
- Each student can have at most three successful reschedules per calendar month.
- Paused students cannot reschedule sessions.

All datetime values are handled with timezone awareness and returned in IST.

### 3. Data Handling and Consistency

The data layer is implemented in `alcovia/store.py`.

Important handling decisions:

- Duplicate session records are deduplicated, keeping the first occurrence.
- Dates in `DD/MM/YYYY` format are interpreted using day-first ordering.
- Student IDs are normalized by trimming whitespace and converting to uppercase.
- Past sessions marked as scheduled are reported as completed when a family summary exists, otherwise as unconfirmed.
- Missing roadmaps return `not_found` rather than an empty roadmap.
- Conflicting roadmap and progress-log information is preserved and surfaced through warnings instead of silently choosing one version.

### 4. FAQ Search

FAQ search is implemented in `alcovia/faq_search.py`.

- Uses keyword-based matching.
- Requires at least one query word to appear in the question.
- Applies a minimum 60% query-word matching threshold.
- Restricts internal FAQs to authorized coaches.
- Returns no result rather than suggesting an unrelated answer.

### 5. Errors and Validation

The service uses structured error responses:

| Error | Meaning |
|---|---|
| `forbidden` | Caller is not authorized for the requested resource. |
| `not_found` | Requested resource does not exist. |
| `invalid_request` | Arguments or business rules are invalid. |
| `needs_clarification` | Additional information is required. |

Unknown arguments are rejected rather than silently ignored.

Datetime inputs without an explicit UTC offset require clarification instead of assuming a timezone.

### 6. Action Logging

Successful operations are appended to `actions_log.jsonl`.

Each record includes:

- Timestamp
- Action name
- Caller ID and role
- Input arguments
- Operation result

Rejected operations are not logged as successful actions.

The action log and in-memory state are reset on startup and through `/reset`.

## Project Structure

```text
alcovia-tool-layer/
│
├── alcovia/
│   ├── access.py
│   ├── app.py
│   ├── errors.py
│   ├── faq_search.py
│   ├── registry.py
│   ├── store.py
│   └── tools.py
│
├── data/
│   ├── coaches.json
│   ├── faqs.json
│   ├── meta.json
│   ├── parents.json
│   ├── progress_logs.json
│   ├── roadmaps.json
│   ├── sample_calls.json
│   ├── sessions.json
│   └── students.json
│
├── tests/
│   └── test_tools.py
│
├── server.py
├── README.md
└── .gitignore
```

## Testing

The project includes 45 unit tests covering tool behavior, authorization, validation, data handling, and business rules.

Run the complete test suite:

```bash
python -m unittest discover -s tests
```

Expected result:

```text
Ran 45 tests

OK
```

---

## Design Philosophy

The implementation follows three core principles:

1. **Centralized rules:** Privacy, validation, and business logic each have a single source of truth.
2. **Fail safely:** Ambiguous requests and unauthorized operations are rejected rather than handled using assumptions.
3. **Preserve data integrity:** Conflicting or incomplete records are surfaced instead of silently modified.

The goal is to provide a predictable, secure, and testable tool layer with minimal dependencies.