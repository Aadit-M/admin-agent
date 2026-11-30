"""Function-calling schemas grouped by domain agent."""


MEETING_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_participant_profiles",
            "description": "Looks up employee profiles by name or group aliases such as all employees or engineering.",
            "parameters": {
                "type": "object",
                "properties": {"names": {"type": "array", "items": {"type": "string"}}},
                "required": ["names"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_optimal_meeting_slots",
            "description": "Finds conflict-free meeting slots within participants' local work hours.",
            "parameters": {
                "type": "object",
                "properties": {
                    "participant_names": {"type": "array", "items": {"type": "string"}},
                    "date_str": {"type": "string", "description": "YYYY-MM-DD"},
                    "duration_minutes": {"type": "integer"},
                },
                "required": ["participant_names", "date_str", "duration_minutes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_calendar_meeting",
            "description": "Books the meeting in the workspace calendar and returns event details and a meeting link.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_time_utc": {"type": "string"},
                    "duration_minutes": {"type": "integer"},
                    "attendee_emails": {"type": "array", "items": {"type": "string"}},
                    "agenda_summary_paragraph": {"type": "string"},
                },
                "required": [
                    "title",
                    "start_time_utc",
                    "duration_minutes",
                    "attendee_emails",
                    "agenda_summary_paragraph",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_calendar_email_invite",
            "description": "Sends and records a calendar invitation for the booked meeting.",
            "parameters": {
                "type": "object",
                "properties": {
                    "attendee_emails": {"type": "array", "items": {"type": "string"}},
                    "subject": {"type": "string"},
                    "start_time_utc": {"type": "string"},
                    "local_time_breakdown": {"type": "string"},
                    "meeting_link": {"type": "string"},
                    "single_paragraph_agenda": {"type": "string"},
                },
                "required": [
                    "attendee_emails",
                    "subject",
                    "start_time_utc",
                    "local_time_breakdown",
                    "meeting_link",
                    "single_paragraph_agenda",
                ],
            },
        },
    },
]

TRAVEL_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "prepare_travel_itinerary",
            "description": (
                "Builds a draft business trip itinerary using destination office information, "
                "coordinates with relevant local contacts by recording outreach requests, and includes local recommendations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "employee_name": {"type": "string"},
                    "destination_city": {"type": "string"},
                    "departure_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "return_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "trip_purpose": {"type": "string"},
                },
                "required": [
                    "employee_name",
                    "destination_city",
                    "departure_date",
                    "return_date",
                    "trip_purpose",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_visa_and_travel_policy",
            "description": "Checks visa requirements and travel budget policy using the employee directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "employee_name": {"type": "string"},
                    "destination_country": {"type": "string"},
                    "trip_purpose": {"type": "string"},
                    "departure_date": {"type": "string"},
                    "estimated_cost_usd": {"type": "number", "description": "Optional estimate; omit if unknown"},
                },
                "required": [
                    "employee_name",
                    "destination_country",
                    "trip_purpose",
                    "departure_date",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_travel_and_visa_approval",
            "description": "Creates the travel and visa approval packet and routes it to the employee's approver.",
            "parameters": {
                "type": "object",
                "properties": {
                    "employee_name": {"type": "string"},
                    "destination_country": {"type": "string"},
                    "visa_type_required": {"type": "string"},
                    "required_documents": {"type": "array", "items": {"type": "string"}},
                    "estimated_cost_usd": {"type": "number"},
                    "policy_verdict": {"type": "string"},
                    "approver_name": {"type": "string"},
                    "justification_summary": {"type": "string"},
                },
                "required": [
                    "employee_name",
                    "destination_country",
                    "visa_type_required",
                    "required_documents",
                    "estimated_cost_usd",
                    "policy_verdict",
                    "approver_name",
                    "justification_summary",
                ],
            },
        },
    },
]

STEERCO_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_steerco_documents",
            "description": (
                "Searches the SteerCo document catalog by topic, chooses the latest matching version, "
                "and returns the authoritative source and document link."
            ),
            "parameters": {
                "type": "object",
                "properties": {"topic": {"type": "string"}},
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "share_steerco_documents",
            "description": "Records the latest matching SteerCo document links shared with the requester or named recipient.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_ids": {"type": "array", "items": {"type": "string"}},
                    "recipient": {"type": "string"},
                },
                "required": ["document_ids", "recipient"],
            },
        },
    },
]

EMAIL_TASK_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "generate_daily_briefing",
            "description": (
                "Builds and stores a daily morning briefing containing today's schedule, important emails, "
                "pending tasks, missed follow-ups, and prioritized action items."
            ),
            "parameters": {
                "type": "object",
                "properties": {"briefing_date": {"type": "string", "description": "YYYY-MM-DD"}},
                "required": ["briefing_date"],
            },
        },
    },
]


def _function(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required or []},
        },
    }


ASSISTANT_TOOLS_SCHEMA = [
    _function(
        "lookup_employees",
        "Looks up people in the company directory by name, role, or department. Pass an empty query for everyone.",
        {"query": {"type": "string"}},
    ),
    _function(
        "get_calendar",
        "Returns calendar events for a date with readable local start and end times. Defaults to the current user.",
        {
            "date_str": {"type": "string", "description": "YYYY-MM-DD, or 'today' / 'tomorrow'"},
            "person": {"type": "string", "description": "Optional employee name; omit for the current user"},
        },
    ),
    _function(
        "get_inbox",
        "Returns the current user's inbox items and the workspace messages AdminHelp has recorded as sent.",
        {"only_unread": {"type": "boolean"}},
    ),
    _function(
        "get_tasks_and_follow_ups",
        "Returns all tasks with overdue / due-today status, plus follow-ups (including missed ones).",
        {},
    ),
    _function(
        "get_travel_records",
        "Returns travel itineraries, travel approval requests, known destination offices and contacts, and travel policy.",
        {},
    ),
    _function(
        "search_steerco_documents",
        "Searches the SteerCo document catalog by topic and returns the latest matching versions (metadata only).",
        {"topic": {"type": "string"}},
        ["topic"],
    ),
    _function(
        "read_steerco_document",
        (
            "Reads the full content of a SteerCo document (purpose, key points, decisions, risks, next steps). "
            "Accepts a document ID, title, or topic. Use this before explaining or summarizing any document."
        ),
        {"document": {"type": "string"}},
        ["document"],
    ),
]
