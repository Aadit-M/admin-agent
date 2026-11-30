"""Deterministic enterprise actions exposed to the specialist agents."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .state import CURRENT_DEMO_DATE, format_local_time, get_current_state


def resolve_participant_list(names_or_groups: list[str]) -> list[str]:
    """Resolve group aliases and employee names to directory keys."""
    directory = get_current_state()["directory"]
    if not names_or_groups:
        return list(directory)

    resolved_keys = []
    for raw in names_or_groups:
        token = raw.strip().lower()
        if token in {"all", "all employees", "everyone", "entire company", "company", "team", "staff", "*"}:
            return list(directory)

        dept_matches = [key for key, emp in directory.items() if token in emp.get("department", "").lower()]
        if dept_matches:
            resolved_keys.extend(key for key in dept_matches if key not in resolved_keys)
            continue

        first_token = token.split()[0]
        if first_token in directory:
            if first_token not in resolved_keys:
                resolved_keys.append(first_token)
        else:
            resolved_keys.extend(
                key for key, emp in directory.items()
                if token in emp["name"].lower() and key not in resolved_keys
            )
    return resolved_keys


def get_participant_profiles(names: list[str]) -> dict:
    keys = resolve_participant_list(names)
    directory = get_current_state()["directory"]
    return {
        "resolved_count": len(keys),
        "profiles": {
            key: {
                "name": directory[key]["name"],
                "role": directory[key]["role"],
                "department": directory[key]["department"],
                "email": directory[key]["email"],
                "timezone": directory[key]["timezone"],
                "work_hours_local": f"{directory[key]['work_hours'][0]}:00 - {directory[key]['work_hours'][1]}:00",
                "busy_blocks_utc": directory[key]["busy_utc"],
            }
            for key in keys
        },
    }


def find_optimal_meeting_slots(
    participant_names: list[str], date_str: str = CURRENT_DEMO_DATE, duration_minutes: int = 30
) -> dict:
    keys = resolve_participant_list(participant_names)
    if not keys:
        return {"date": date_str, "resolved_participants": [], "matching_slots": []}
    date_str = _resolve_date(date_str)

    directory = get_current_state()["directory"]
    duration_minutes = int(duration_minutes or 30)
    base_date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=ZoneInfo("UTC"))
    duration = timedelta(minutes=duration_minutes)
    available_slots = []

    for index in range(48):
        slot_start_utc = base_date + timedelta(minutes=30 * index)
        slot_end_utc = slot_start_utc + duration
        local_times_display = {}

        for key in keys:
            employee = directory[key]
            local_start = slot_start_utc.astimezone(ZoneInfo(employee["timezone"]))
            local_end = slot_end_utc.astimezone(ZoneInfo(employee["timezone"]))
            work_start, work_end = employee["work_hours"]
            if (
                local_start.hour < work_start
                or local_end.hour > work_end
                or (local_end.hour == work_end and local_end.minute > 0)
            ):
                break

            is_busy = False
            for busy_start, busy_end in employee["busy_utc"]:
                busy_start_dt = datetime.fromisoformat(busy_start.replace("Z", "+00:00"))
                busy_end_dt = datetime.fromisoformat(busy_end.replace("Z", "+00:00"))
                if slot_start_utc < busy_end_dt and busy_start_dt < slot_end_utc:
                    is_busy = True
                    break
            if is_busy:
                break

            local_times_display[employee["name"]] = (
                f"{local_start.strftime('%I:%M %p')} - {local_end.strftime('%I:%M %p')} "
                f"({employee['timezone']})"
            )
        else:
            available_slots.append({
                "start_time_utc": slot_start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end_time_utc": slot_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "local_times": local_times_display,
            })

    return {
        "date": date_str,
        "resolved_participants": [directory[key]["name"] for key in keys],
        "matching_slots": available_slots[:3],
    }


def book_calendar_meeting(
    title: str,
    start_time_utc: str,
    duration_minutes: int,
    attendee_emails: list[str],
    agenda_summary_paragraph: str,
) -> dict:
    state = get_current_state()
    if any(email.lower() in {"all", "all employees", "everyone"} for email in attendee_emails):
        attendee_emails = [employee["email"] for employee in state["directory"].values()]

    slug = "".join(char if char.isalnum() else "-" for char in title.lower()).strip("-")[:25]
    event = {
        "event_id": f"EVT-{len(state['calendar_events']) + 1001}",
        "title": title,
        "start_time_utc": start_time_utc,
        "duration_minutes": int(duration_minutes),
        "attendees": attendee_emails,
        "meeting_link": f"https://meet.company.com/{slug}",
        "agenda": agenda_summary_paragraph,
        "status": "CONFIRMED",
    }
    state["calendar_events"].append(event)

    start_dt = datetime.fromisoformat(start_time_utc.replace("Z", "+00:00"))
    end_time_utc = (start_dt + timedelta(minutes=int(duration_minutes))).strftime("%Y-%m-%dT%H:%M:%SZ")
    for employee in state["directory"].values():
        if employee["email"] in attendee_emails:
            employee["busy_utc"].append((start_time_utc, end_time_utc))
    return event


def send_calendar_email_invite(
    attendee_emails: list[str],
    subject: str,
    start_time_utc: str,
    local_time_breakdown: str,
    meeting_link: str,
    single_paragraph_agenda: str,
) -> dict:
    state = get_current_state()
    if any(email.lower() in {"all", "all employees", "everyone"} for email in attendee_emails):
        attendee_emails = [employee["email"] for employee in state["directory"].values()]

    email_payload = {
        "email_id": f"MSG-{uuid.uuid4().hex[:6].upper()}",
        "category": "MEETING",
        "from": "AdminHelp Meeting Agent",
        "to": attendee_emails,
        "subject": f"Calendar Invite: {subject}",
        "sent_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "body": (
            f"The meeting is scheduled for {local_time_breakdown}. "
            f"Agenda: {single_paragraph_agenda} Meeting link: {meeting_link}"
        ),
        "start_time_utc": start_time_utc,
        "local_time_breakdown": local_time_breakdown,
        "meeting_link": meeting_link,
        "single_paragraph_agenda": single_paragraph_agenda,
    }
    state["sent_emails"].append(email_payload)
    return {"status": "SENT", "email_id": email_payload["email_id"], "recipients": attendee_emails}


def prepare_travel_itinerary(
    employee_name: str,
    destination_city: str,
    departure_date: str,
    return_date: str,
    trip_purpose: str,
) -> dict:
    state = get_current_state()
    if not resolve_participant_list([employee_name]):
        raise ValueError(f"No directory match found for traveler '{employee_name}'.")
    start_date = datetime.strptime(departure_date, "%Y-%m-%d").date()
    end_date = datetime.strptime(return_date, "%Y-%m-%d").date()
    if end_date < start_date:
        raise ValueError("The return date must be on or after the departure date.")

    destination_key = destination_city.strip().lower()
    destination = next(
        (value for key, value in state["travel_contacts"].items() if key in destination_key or destination_key in key),
        None,
    )
    contacts = destination["contacts"] if destination else []
    itinerary_days = []
    current_day = start_date
    while current_day <= end_date:
        if current_day == start_date:
            agenda = "Travel and arrival; confirm local transport and check-in details."
        elif current_day == end_date:
            agenda = "Close out meetings, confirm return transfer, and depart."
        else:
            agenda = f"Workday at the {destination['office'] if destination else destination_city} for {trip_purpose}."
        itinerary_days.append({"date": current_day.isoformat(), "plan": agenda})
        current_day += timedelta(days=1)

    coordination_requests = []
    for contact in contacts:
        request = {
            "request_id": f"TRC-{len(state['travel_coordination']) + 201}",
            "employee_name": employee_name,
            "contact_name": contact["name"],
            "contact_email": contact["email"],
            "contact_role": contact["role"],
            "destination": destination["city"],
            "departure_date": departure_date,
            "return_date": return_date,
            "trip_purpose": trip_purpose,
            "message": (
                f"Please help coordinate {employee_name}'s visit to {destination['city']} "
                f"from {departure_date} to {return_date} for {trip_purpose}. "
                "Please confirm availability, office access, and any local arrangements."
            ),
            "status": "OUTREACH_DRAFTED",
        }
        state["travel_coordination"].append(request)
        coordination_requests.append(request)

    itinerary = {
        "itinerary_id": f"ITN-{len(state['travel_itineraries']) + 401}",
        "employee_name": employee_name,
        "destination": destination["city"] if destination else destination_city,
        "country": destination["country"] if destination else "",
        "office": destination["office"] if destination else "No office details in workspace",
        "timezone": destination["timezone"] if destination else "",
        "departure_date": departure_date,
        "return_date": return_date,
        "trip_purpose": trip_purpose,
        "days": itinerary_days,
        "recommendations": destination["recommendations"] if destination else [
            "Confirm a local host, office address, and transport needs before finalizing travel."
        ],
        "coordination_requests": coordination_requests,
        "status": "DRAFT_READY_FOR_REVIEW",
    }
    state["travel_itineraries"].append(itinerary)
    traveler = state["directory"][resolve_participant_list([employee_name])[0]]
    state["sent_emails"].append({
        "email_id": f"MSG-{uuid.uuid4().hex[:6].upper()}",
        "category": "TRAVEL",
        "from": "AdminHelp Travel Agent",
        "to": [traveler["email"]],
        "subject": f"Draft itinerary ready: {itinerary['destination']} ({departure_date}–{return_date})",
        "sent_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "body": (
            f"Hi {traveler['name']}, a draft itinerary is ready for your {itinerary['destination']} "
            f"trip from {departure_date} to {return_date} for {trip_purpose}. "
            "Please review it in the Travel desk. Destination-contact outreach remains a draft, "
            "and no flights or hotels have been booked."
        ),
        "related_id": itinerary["itinerary_id"],
    })
    return itinerary


def evaluate_visa_and_travel_policy(
    employee_name: str,
    destination_country: str,
    trip_purpose: str,
    departure_date: str,
    estimated_cost_usd: float | None = None,
) -> dict:
    keys = resolve_participant_list([employee_name])
    if not keys:
        raise ValueError(f"No directory match found for traveler '{employee_name}'.")
    employee = get_current_state()["directory"][keys[0]]
    citizenship = employee.get("citizenship", "Unknown")
    destination_text = destination_country.strip().upper()
    destination_record = next(
        (
            value for value in get_current_state()["travel_contacts"].values()
            if value["city"].upper() in destination_text or value["country"].upper() in destination_text
        ),
        None,
    )
    destination = destination_record["country"].upper() if destination_record else destination_text
    cost = float(estimated_cost_usd) if estimated_cost_usd else None
    cap = get_current_state()["corporate_policies"]["flight_hotel_cap_usd"]

    if citizenship.upper() == destination or (
        citizenship == "UK" and destination in {"UNITED KINGDOM", "LONDON", "UK"}
    ):
        visa_type = "Domestic / No Visa Required"
        documents = ["Corporate ID Badge"]
    elif citizenship == "India" and destination in {"UK", "UNITED KINGDOM", "LONDON"}:
        visa_type = "UK Standard Visitor (Business) Visa"
        documents = ["Valid Passport (6m+)", "UK Sponsor Invitation Letter", "Corporate Bank Guarantee"]
    elif citizenship == "India" and destination in {"USA", "US", "UNITED STATES", "NEW YORK"}:
        visa_type = "US B-1 Business Visitor Visa"
        documents = ["DS-160 Confirmation", "US Office Invitation Letter", "Travel Itinerary"]
    elif citizenship == "UK" and destination in {"USA", "US", "UNITED STATES", "NEW YORK"}:
        visa_type = "US ESTA (Visa Waiver Program)"
        documents = ["Electronic Passport", "ESTA Registration Receipt"]
    else:
        visa_type = f"Standard Business Entry Visa ({citizenship} -> {destination_country})"
        documents = ["Valid Passport", "Host Office Invitation Letter"]

    return {
        "employee": employee["name"],
        "citizenship_inferred": citizenship,
        "manager_inferred": employee["manager"],
        "destination_country": destination_country,
        "departure_date": departure_date,
        "trip_purpose": trip_purpose,
        "visa_type_required": visa_type,
        "required_documents": documents,
        "estimated_cost_usd": cost,
        "policy_budget_cap_usd": cap,
        "policy_verdict": (
            "COST_ESTIMATE_REQUIRED" if cost is None else
            "COMPLIANT" if cost <= cap else
            "OVER_CAP_REQUIRES_VP_OVERRIDE"
        ),
    }


def submit_travel_and_visa_approval(
    employee_name: str,
    destination_country: str,
    visa_type_required: str,
    required_documents: list[str],
    estimated_cost_usd: float,
    policy_verdict: str,
    approver_name: str,
    justification_summary: str,
) -> dict:
    state = get_current_state()
    packet = {
        "request_id": f"TRV-{len(state['travel_visa_requests']) + 501}",
        "employee_name": employee_name,
        "destination": destination_country,
        "visa_type": visa_type_required,
        "required_documents": required_documents,
        "estimated_cost_usd": float(estimated_cost_usd),
        "policy_verdict": policy_verdict,
        "routed_to_approver": approver_name,
        "status": (
            "APPROVED_AND_VISA_PACKET_ISSUED" if policy_verdict == "COMPLIANT" else
            "PENDING_COST_ESTIMATE" if policy_verdict == "COST_ESTIMATE_REQUIRED" else
            "PENDING_VP_BUDGET_SIGNOFF"
        ),
        "justification_summary": justification_summary,
    }
    state["travel_visa_requests"].append(packet)
    return packet


def search_steerco_documents(topic: str) -> dict:
    """Return the newest catalog entry for each matching SteerCo topic."""
    terms = {term for term in topic.lower().replace("/", " ").split() if len(term) > 2}
    stop_words = {"latest", "report", "reports", "material", "materials", "document", "documents", "steerco"}
    terms -= stop_words
    catalog = get_current_state()["document_catalog"]
    scored = []
    for document in catalog:
        doc_terms = set(document["topic"].lower().split()) | set(document["title"].lower().split())
        overlap = terms & doc_terms
        if overlap:
            scored.append((len(overlap) / max(len(terms), 1), document))

    if not scored:
        return {
            "topic": topic,
            "documents": [],
            "available_topics": sorted({document["topic"] for document in catalog}),
            "message": "No matching SteerCo documents were found. Choose one of the available topics.",
        }

    best_score = max(score for score, _ in scored)
    best_matches = [document for score, document in scored if score == best_score]
    latest_by_topic = {}
    for document in sorted(best_matches, key=lambda item: item["updated_at"], reverse=True):
        latest_by_topic.setdefault(document["topic"], document)
    documents = [
        {key: value for key, value in document.items() if key != "content"}
        for document in latest_by_topic.values()
    ]
    remember_documents([document["document_id"] for document in documents])
    return {
        "topic": topic,
        "documents": documents,
        "source_count": len(documents),
    }


def share_steerco_documents(document_ids: list[str], recipient: str) -> dict:
    state = get_current_state()
    catalog = state["document_catalog"]
    requested = [document for document in catalog if document["document_id"] in document_ids]
    if not requested:
        raise ValueError("No matching SteerCo document IDs were provided.")

    latest_documents = []
    for document in requested:
        latest = max(
            (item for item in catalog if item["topic"] == document["topic"]),
            key=lambda item: item["updated_at"],
        )
        if latest not in latest_documents:
            latest_documents.append(latest)

    remember_documents([document["document_id"] for document in latest_documents])
    share = {
        "share_id": f"DOC-{uuid.uuid4().hex[:8].upper()}",
        "recipient": recipient,
        "documents": [
            {key: value for key, value in document.items() if key != "content"}
            for document in latest_documents
        ],
        "shared_at": datetime.now().isoformat(timespec="seconds"),
        "status": "SHARED",
    }
    state["shared_documents"].append(share)
    return share


def generate_daily_briefing(briefing_date: str = CURRENT_DEMO_DATE) -> dict:
    """Collect and persist the user's schedule, inbox priorities, and open work."""
    datetime.strptime(briefing_date, "%Y-%m-%d")
    state = get_current_state()
    user_email = state["directory"][state["current_user"]]["email"]
    user_timezone = state["directory"][state["current_user"]]["timezone"]
    schedule = [
        {**event, "local_start": format_local_time(event["start_time_utc"], user_timezone)}
        for event in state["calendar_events"]
        if event["start_time_utc"].startswith(briefing_date) and user_email in event["attendees"]
    ]
    important_emails = [
        email for email in state["important_emails"]
        if email["priority"] == "HIGH" or email["status"] == "UNREAD"
    ]
    pending_tasks = [
        {
            **task,
            "timeliness": (
                "OVERDUE" if task["due_date"] < briefing_date else
                "DUE_TODAY" if task["due_date"] == briefing_date else
                "UPCOMING"
            ),
        }
        for task in state["tasks"] if task["status"] in {"PENDING", "IN_PROGRESS"}
    ]
    missed_follow_ups = [
        follow_up for follow_up in state["follow_ups"]
        if follow_up["status"] == "MISSED"
    ]
    action_items = [
        {
            "source": "task",
            "id": task["task_id"],
            "priority": task["priority"],
            "description": task["title"],
            "owner": task["owner"],
            "due_date": task["due_date"],
            "timeliness": task["timeliness"],
        }
        for task in pending_tasks
    ]
    action_items.extend(
        {
            "source": "email",
            "id": email["email_id"],
            "priority": email["priority"],
            "description": email["action"],
            "owner": "",
            "due_date": briefing_date,
            "timeliness": "DUE_TODAY",
        }
        for email in important_emails
    )
    action_items.extend(
        {
            "source": "missed_follow_up",
            "id": follow_up["follow_up_id"],
            "priority": "HIGH",
            "description": follow_up["description"],
            "owner": follow_up["owner"],
            "due_date": follow_up["due_date"],
            "timeliness": "OVERDUE",
        }
        for follow_up in missed_follow_ups
    )
    action_items.sort(key=lambda item: (item["priority"] != "HIGH", item["due_date"]))

    briefing = {
        "briefing_id": f"BRF-{len(state['briefing_history']) + 701}",
        "briefing_date": briefing_date,
        "schedule": schedule,
        "important_emails": important_emails,
        "pending_tasks": pending_tasks,
        "missed_follow_ups": missed_follow_ups,
        "action_items": action_items,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    state["briefing_history"].append(briefing)
    state["latest_briefing"] = briefing
    return briefing


def remember_documents(document_ids: list[str]) -> None:
    """Track the documents most recently discussed so follow-ups can refer to them."""
    state = get_current_state()
    recent = [doc_id for doc_id in state.setdefault("recent_documents", []) if doc_id not in document_ids]
    state["recent_documents"] = (recent + list(document_ids))[-5:]


def _resolve_date(date_str: str) -> str:
    if not date_str or date_str.strip().lower() in {"today", "now"}:
        return CURRENT_DEMO_DATE
    if date_str.strip().lower() == "tomorrow":
        return (datetime.strptime(CURRENT_DEMO_DATE, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    datetime.strptime(date_str, "%Y-%m-%d")
    return date_str


# ---------------------------------------------------------------------------
# Read-only lookups used by the workspace assistant to answer questions.
# ---------------------------------------------------------------------------

def lookup_employees(query: str = "") -> dict:
    """Return directory profiles matching a name, department, or role (all when empty)."""
    directory = get_current_state()["directory"]
    token = query.strip().lower()
    if not token or token in {"all", "everyone", "all employees"}:
        keys = list(directory)
    else:
        keys = [
            key for key, emp in directory.items()
            if token in key or token in emp["name"].lower() or token in emp["role"].lower()
            or token in emp["department"].lower()
        ] or resolve_participant_list([query])
    return {
        "query": query,
        "match_count": len(keys),
        "employees": [
            {
                "name": directory[key]["name"],
                "role": directory[key]["role"],
                "department": directory[key]["department"],
                "email": directory[key]["email"],
                "timezone": directory[key]["timezone"],
                "work_hours_local": f"{directory[key]['work_hours'][0]}:00 - {directory[key]['work_hours'][1]}:00",
                "citizenship": directory[key]["citizenship"],
                "manager": directory[key]["manager"],
            }
            for key in keys
        ],
        "note": "" if keys else "No employee in the directory matches this query.",
    }


def get_calendar(date_str: str = CURRENT_DEMO_DATE, person: str = "") -> dict:
    """Return calendar events for a date with readable local times."""
    state = get_current_state()
    directory = state["directory"]
    date_str = _resolve_date(date_str)
    keys = resolve_participant_list([person]) if person.strip() else [state["current_user"]]
    if not keys:
        return {"date": date_str, "events": [], "note": f"No employee matches '{person}'."}
    emails = {directory[key]["email"] for key in keys}
    viewer = directory[keys[0]]
    events = []
    for event in sorted(state["calendar_events"], key=lambda item: item["start_time_utc"]):
        if not event["start_time_utc"].startswith(date_str) or not emails & set(event["attendees"]):
            continue
        end_utc = (
            datetime.fromisoformat(event["start_time_utc"].replace("Z", "+00:00"))
            + timedelta(minutes=int(event.get("duration_minutes") or 30))
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        events.append({
            "title": event["title"],
            "local_start": format_local_time(event["start_time_utc"], viewer["timezone"]),
            "local_end": format_local_time(end_utc, viewer["timezone"]),
            "duration_minutes": event.get("duration_minutes"),
            "attendees": [
                next((emp["name"] for emp in directory.values() if emp["email"] == email), email)
                for email in event["attendees"]
            ],
            "agenda": event.get("agenda", ""),
            "status": event.get("status", ""),
        })
    return {
        "date": date_str,
        "calendar_owner": [directory[key]["name"] for key in keys],
        "times_shown_in": viewer["timezone"],
        "events": events,
        "note": "" if events else "No events are scheduled on this date.",
    }


def get_inbox(only_unread: bool = False) -> dict:
    """Return the user's inbox items and the messages AdminHelp has recorded as sent."""
    state = get_current_state()
    inbox = [
        email for email in state["important_emails"]
        if not only_unread or email["status"] == "UNREAD"
    ]
    sent = [
        {key: email.get(key) for key in ("email_id", "category", "to", "subject", "sent_at", "body")}
        for email in state["sent_emails"]
    ]
    return {
        "inbox": inbox,
        "sent_by_adminhelp": sent,
        "note": "These are workspace records; AdminHelp does not deliver email externally.",
    }


def get_tasks_and_follow_ups() -> dict:
    """Return tasks (with overdue/due-today status) and follow-ups."""
    state = get_current_state()
    tasks = [
        {
            **task,
            "timeliness": (
                "OVERDUE" if task["due_date"] < CURRENT_DEMO_DATE else
                "DUE_TODAY" if task["due_date"] == CURRENT_DEMO_DATE else
                "UPCOMING"
            ),
        }
        for task in state["tasks"]
    ]
    return {"today": CURRENT_DEMO_DATE, "tasks": tasks, "follow_ups": state["follow_ups"]}


def get_travel_records() -> dict:
    """Return travel itineraries, approvals, destination offices, and travel policy."""
    state = get_current_state()
    return {
        "itineraries": state["travel_itineraries"],
        "approval_requests": state["travel_visa_requests"],
        "known_destination_offices": [
            {"city": value["city"], "country": value["country"], "office": value["office"],
             "contacts": value["contacts"]}
            for value in state["travel_contacts"].values()
        ],
        "policies": state["corporate_policies"],
        "note": "Itineraries are drafts; AdminHelp does not book flights or hotels.",
    }


def read_steerco_document(document: str) -> dict:
    """Return the full content of a SteerCo document by ID, title, or topic."""
    catalog = get_current_state()["document_catalog"]
    query = document.strip().lower()
    match = next((doc for doc in catalog if doc["document_id"].lower() == query), None)
    if match is None:
        match = next((doc for doc in catalog if doc["title"].lower() == query), None)
    if match is None:
        search = search_steerco_documents(document)
        if not search["documents"]:
            return {
                "found": False,
                "message": "No document matches that name or topic.",
                "available_documents": [
                    {"document_id": doc["document_id"], "title": doc["title"], "version": doc["version"]}
                    for doc in catalog
                ],
            }
        match = next(doc for doc in catalog if doc["document_id"] == search["documents"][0]["document_id"])
    latest = max((doc for doc in catalog if doc["topic"] == match["topic"]), key=lambda doc: doc["updated_at"])
    remember_documents([match["document_id"]])
    return {
        "found": True,
        "document_id": match["document_id"],
        "title": match["title"],
        "version": match["version"],
        "updated_at": match["updated_at"],
        "source": match["source"],
        "summary": match["summary"],
        "content": match.get("content", {}),
        "is_latest_version": latest["document_id"] == match["document_id"],
        "latest_version": None if latest is match else {
            "document_id": latest["document_id"], "title": latest["title"], "version": latest["version"],
        },
    }


TOOL_FUNCTIONS = {
    "get_participant_profiles": get_participant_profiles,
    "find_optimal_meeting_slots": find_optimal_meeting_slots,
    "book_calendar_meeting": book_calendar_meeting,
    "send_calendar_email_invite": send_calendar_email_invite,
    "prepare_travel_itinerary": prepare_travel_itinerary,
    "evaluate_visa_and_travel_policy": evaluate_visa_and_travel_policy,
    "submit_travel_and_visa_approval": submit_travel_and_visa_approval,
    "search_steerco_documents": search_steerco_documents,
    "share_steerco_documents": share_steerco_documents,
    "generate_daily_briefing": generate_daily_briefing,
    "lookup_employees": lookup_employees,
    "get_calendar": get_calendar,
    "get_inbox": get_inbox,
    "get_tasks_and_follow_ups": get_tasks_and_follow_ups,
    "get_travel_records": get_travel_records,
    "read_steerco_document": read_steerco_document,
}
