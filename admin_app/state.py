"""Session state initialization and ambient enterprise context."""

from contextvars import ContextVar, Token
from contextlib import contextmanager
from typing import Iterator


CURRENT_DEMO_DATE = "2026-11-02"

_current_state: ContextVar[dict | None] = ContextVar("admin_agent_state", default=None)


class EnterpriseState(dict):
    """Dictionary-backed state retaining the existing tool attribute interface."""

    def __getattr__(self, key: str):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


def create_initial_state() -> dict:
    """Create a fresh workspace with seeded company and operations data."""
    return EnterpriseState({
        "demo_date": CURRENT_DEMO_DATE,
        "current_user": "alice",
        "directory": {
            "alice": {
                "name": "Alice Carter",
                "role": "VP of Engineering",
                "department": "Engineering",
                "email": "alice@company.com",
                "timezone": "America/New_York",
                "citizenship": "USA",
                "manager": "CEO",
                "work_hours": (8, 18),
                "busy_utc": [
                    ("2026-11-02T14:00:00Z", "2026-11-02T15:00:00Z"),
                    ("2026-11-02T16:00:00Z", "2026-11-02T17:00:00Z"),
                ],
            },
            "bob": {
                "name": "Bob Lindqvist",
                "role": "Staff Engineer",
                "department": "Engineering",
                "email": "bob@company.com",
                "timezone": "Europe/London",
                "citizenship": "UK",
                "manager": "Alice Carter",
                "work_hours": (9, 18),
                "busy_utc": [
                    ("2026-11-02T10:00:00Z", "2026-11-02T11:30:00Z"),
                    ("2026-11-02T13:30:00Z", "2026-11-02T15:00:00Z"),
                ],
            },
            "priya": {
                "name": "Priya Sharma",
                "role": "HR & People Ops Lead",
                "department": "HR & Operations",
                "email": "priya@company.com",
                "timezone": "Asia/Kolkata",
                "citizenship": "India",
                "manager": "Alice Carter",
                "work_hours": (9, 19),
                "busy_utc": [("2026-11-02T09:00:00Z", "2026-11-02T11:00:00Z")],
            },
        },
        "corporate_policies": {
            "flight_hotel_cap_usd": 2500.0,
            "default_meeting_duration_mins": 30,
        },
        "travel_contacts": {
            "london": {
                "city": "London",
                "country": "United Kingdom",
                "timezone": "Europe/London",
                "office": "London office",
                "contacts": [
                    {"name": "Bob Lindqvist", "email": "bob@company.com", "role": "Local engineering host"},
                    {"name": "London Workplace Desk", "email": "london-office@company.com", "role": "Workplace and arrival support"},
                ],
                "recommendations": [
                    "Confirm office access and local transport before departure.",
                    "Keep the first morning open for the host meeting and office orientation.",
                ],
            },
            "new york": {
                "city": "New York",
                "country": "United States",
                "timezone": "America/New_York",
                "office": "New York headquarters",
                "contacts": [
                    {"name": "Alice Carter", "email": "alice@company.com", "role": "Executive host"},
                    {"name": "New York Workplace Desk", "email": "nyc-office@company.com", "role": "Workplace and arrival support"},
                ],
                "recommendations": [
                    "Confirm headquarters access and ground transport before departure.",
                    "Reserve the first afternoon for the executive host and planning sessions.",
                ],
            },
        },
        "document_catalog": [
            {
                "document_id": "STEERCO-STRATEGY-2026-11-01",
                "title": "Global Strategy & AI Roadmap — November 2026",
                "topic": "global strategy AI roadmap",
                "source": "SteerCo / Strategy",
                "version": "v4.2",
                "updated_at": "2026-11-01",
                "url": "https://docs.company.com/steerco/global-strategy-ai-roadmap",
                "summary": "Executive priorities, AI investment milestones, and November steering decisions.",
            },
            {
                "document_id": "STEERCO-STRATEGY-2026-10-25",
                "title": "Global Strategy & AI Roadmap — October 2026",
                "topic": "global strategy AI roadmap",
                "source": "SteerCo / Strategy",
                "version": "v4.1",
                "updated_at": "2026-10-25",
                "url": "https://docs.company.com/steerco/global-strategy-ai-roadmap",
                "summary": "Prior version of the executive strategy and AI roadmap.",
            },
            {
                "document_id": "STEERCO-PEOPLE-2026-10-30",
                "title": "People Operations Quarterly Review — Q4 2026",
                "topic": "people operations HR headcount",
                "source": "SteerCo / People",
                "version": "v2.0",
                "updated_at": "2026-10-30",
                "url": "https://docs.company.com/steerco/people-operations-q4",
                "summary": "Quarterly workforce priorities, hiring outlook, and people operations risks.",
            },
            {
                "document_id": "STEERCO-FINANCE-2026-10-28",
                "title": "Operating Plan & Budget — Q4 2026",
                "topic": "operating plan budget finance",
                "source": "SteerCo / Finance",
                "version": "v3.1",
                "updated_at": "2026-10-28",
                "url": "https://docs.company.com/steerco/operating-plan-q4",
                "summary": "Current operating plan, budget assumptions, and executive financial decisions.",
            },
        ],
        "calendar_events": [
            {
                "event_id": "EVT-0901",
                "title": "Bob's London engineering review",
                "start_time_utc": "2026-11-02T10:00:00Z",
                "duration_minutes": 90,
                "attendees": ["bob@company.com"],
                "meeting_link": "https://meet.company.com/london-engineering-review",
                "agenda": "Review the London engineering team's current priorities and delivery risks.",
                "status": "PRE-SCHEDULED",
            },
            {
                "event_id": "EVT-0902",
                "title": "Priya's People Ops hiring sync",
                "start_time_utc": "2026-11-02T09:00:00Z",
                "duration_minutes": 120,
                "attendees": ["priya@company.com"],
                "meeting_link": "https://meet.company.com/people-ops-hiring-sync",
                "agenda": "Review open roles, interview plans, and hiring updates.",
                "status": "PRE-SCHEDULED",
            },
            {
                "event_id": "EVT-0903",
                "title": "Bob's platform planning session",
                "start_time_utc": "2026-11-02T13:30:00Z",
                "duration_minutes": 90,
                "attendees": ["bob@company.com"],
                "meeting_link": "https://meet.company.com/platform-planning",
                "agenda": "Coordinate platform work and upcoming engineering milestones.",
                "status": "PRE-SCHEDULED",
            },
            {
                "event_id": "EVT-0904",
                "title": "Alice's engineering leadership check-in",
                "start_time_utc": "2026-11-02T14:00:00Z",
                "duration_minutes": 60,
                "attendees": ["alice@company.com"],
                "meeting_link": "https://meet.company.com/engineering-leadership-check-in",
                "agenda": "Align on engineering leadership updates and decisions.",
                "status": "PRE-SCHEDULED",
            },
            {
                "event_id": "EVT-0905",
                "title": "Alice's executive roadmap review",
                "start_time_utc": "2026-11-02T16:00:00Z",
                "duration_minutes": 60,
                "attendees": ["alice@company.com"],
                "meeting_link": "https://meet.company.com/executive-roadmap-review",
                "agenda": "Review executive roadmap decisions and follow-up actions.",
                "status": "PRE-SCHEDULED",
            },
        ],
        "sent_emails": [],
        "travel_visa_requests": [],
        "travel_itineraries": [],
        "travel_coordination": [],
        "shared_documents": [],
        "important_emails": [
            {
                "email_id": "MAIL-2401",
                "sender": "Alice Carter",
                "subject": "Decision needed: Q4 AI roadmap funding",
                "received_at": "2026-11-02T08:12:00",
                "priority": "HIGH",
                "status": "UNREAD",
                "action": "Review the revised funding options before the 11:00 SteerCo check-in.",
            },
            {
                "email_id": "MAIL-2398",
                "sender": "London Workplace Desk",
                "subject": "Visitor access details for Priya's London trip",
                "received_at": "2026-11-01T16:40:00",
                "priority": "NORMAL",
                "status": "UNREAD",
                "action": "Confirm arrival time so a visitor badge can be prepared.",
            },
            {
                "email_id": "MAIL-2391",
                "sender": "Finance Operations",
                "subject": "Q4 cost-center review",
                "received_at": "2026-10-30T15:25:00",
                "priority": "HIGH",
                "status": "READ",
                "action": "Send the approved Engineering cost-center owner list.",
            },
        ],
        "tasks": [
            {
                "task_id": "TASK-801",
                "title": "Review AI roadmap funding options",
                "owner": "Alice Carter",
                "due_date": "2026-11-02",
                "status": "PENDING",
                "priority": "HIGH",
            },
            {
                "task_id": "TASK-802",
                "title": "Confirm London visitor access and arrival time",
                "owner": "Priya Sharma",
                "due_date": "2026-11-02",
                "status": "PENDING",
                "priority": "NORMAL",
            },
            {
                "task_id": "TASK-803",
                "title": "Send Engineering cost-center owner list",
                "owner": "Alice Carter",
                "due_date": "2026-10-30",
                "status": "PENDING",
                "priority": "HIGH",
            },
        ],
        "follow_ups": [
            {
                "follow_up_id": "FOLLOW-301",
                "description": "Reply to Finance Operations with the Engineering cost-center owners.",
                "owner": "Alice Carter",
                "due_date": "2026-10-30",
                "status": "MISSED",
                "related_email_id": "MAIL-2391",
            },
        ],
        "briefing_history": [],
        "latest_briefing": None,
        "routing_trace": [],
        "tool_logs": [],
        "last_graph_state": {},
        "final_summary": None,
    })


def get_current_state() -> dict:
    """Return state bound to the current API request."""
    state = _current_state.get()
    if state is None:
        raise RuntimeError("No enterprise session state is bound to this request.")
    return state


@contextmanager
def bind_state(state: dict) -> Iterator[None]:
    """Bind one session to the current execution context."""
    token: Token = _current_state.set(state)
    try:
        yield
    finally:
        _current_state.reset(token)


def build_ambient_context() -> str:
    """Build the company context available to each specialist agent."""
    state = get_current_state()
    roster_lines = [
        f"- {emp['name']} (Key: '{key}', Role: {emp['role']}, Dept: {emp['department']}, "
        f"Email: {emp['email']}, TZ: {emp['timezone']}, Citizenship: {emp['citizenship']}, "
        f"Manager: {emp['manager']})"
        for key, emp in state["directory"].items()
    ]
    document_lines = [
        f"- {doc['title']} ({doc['version']}, updated {doc['updated_at']}, source {doc['source']})"
        for doc in state["document_catalog"]
    ]
    current_user = state["directory"][state["current_user"]]
    return (
        f"CURRENT DATE: {CURRENT_DEMO_DATE}\n"
        f"CURRENT USER: {current_user['name']} ({current_user['email']})\n"
        f"ACTIVE EMPLOYEE DIRECTORY ({len(roster_lines)} employees):\n"
        + "\n".join(roster_lines)
        + "\n\nCURRENT STEERCO DOCUMENTS:\n"
        + "\n".join(document_lines)
        + "\n\nCORPORATE POLICY DEFAULTS:\n"
        f"- Default Meeting Duration: {state['corporate_policies']['default_meeting_duration_mins']} minutes\n"
        f"- Travel Budget Review Threshold: ${state['corporate_policies']['flight_hotel_cap_usd']:.0f}"
    )
