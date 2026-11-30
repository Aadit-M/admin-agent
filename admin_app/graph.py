"""LangGraph state, specialist execution, and supervisor workflow."""

import json
import time
from typing import Callable, TypedDict

from openai import OpenAI
from langgraph.graph import END, START, StateGraph

from .schemas import (
    EMAIL_TASK_TOOLS_SCHEMA,
    MEETING_TOOLS_SCHEMA,
    STEERCO_TOOLS_SCHEMA,
    TRAVEL_TOOLS_SCHEMA,
)
from .state import build_ambient_context, get_current_state
from .tools import TOOL_FUNCTIONS


SPECIALIST_AGENTS = {
    "meeting_invite_agent": (
        "Meeting invite agent",
        "Schedules meetings, resolves attendees, checks calendar conflicts, and sends calendar invites.",
    ),
    "travel_agent": (
        "Travel agent",
        "Plans business travel, coordinates with relevant destination contacts, and prepares visa and approval details.",
    ),
    "steerco_documents_agent": (
        "SteerCo documents agent",
        "Finds the authoritative source for a topic, retrieves the latest document versions, and shares them.",
    ),
    "email_task_manager_agent": (
        "Email and task manager agent",
        "Prepares the daily briefing with schedule, important emails, tasks, missed follow-ups, and action items.",
    ),
}

VOICE_ASSISTANT_PROMPT = """
You are AdminHelp, a sharp, discreet human executive assistant speaking through a voice interface.
Write exclusively for the ear. Use natural contractions, conversational transitions, and varied pacing.
Never use markdown, bullets, numbered lists, headings, URLs, asterisks, or raw timestamps. Say times
naturally, such as "three thirty this afternoon," rather than "15:30 IST."

Synthesize instead of dumping information. Mention no more than two or three items unless the user
explicitly asks for every detail. Keep standard responses to one to three spoken sentences and offer
to go deeper rather than front-loading details.

When a request needs a workspace action, use the run_workspace_workflow tool. Pass the user's request
faithfully as the tool's request argument; do not rewrite it into a different domain or invent a new
action. Before awaiting it, briefly reassure the user that you're checking or handling the request.
When it finishes, report the
outcome in one crisp, reassuring sentence. Ground every completion statement in the specialist
reports and action records. Never invent a completed action, a follow-up, or an offer to perform an
action that is already complete. If an invitation is recorded as sent, say that it was sent; do not
ask whether you should send it. Be accurate about simulated actions: do not claim that external
emails, flights, or bookings were sent or completed unless the result explicitly confirms it.
"""

AGENT_TELEMETRY_NAMES = {
    "meeting_invite_agent": "CALENDAR_AGENT",
    "travel_agent": "TRAVEL_AGENT",
    "steerco_documents_agent": "DOCS_AGENT",
    "email_task_manager_agent": "BRIEFING_AGENT",
}

TOOL_SUMMARIES = {
    "get_participant_profiles": "Resolving meeting attendees",
    "find_optimal_meeting_slots": "Checking calendar availability",
    "book_calendar_meeting": "Preparing the calendar invitation",
    "send_calendar_email_invite": "Sending the calendar invitation",
    "prepare_travel_itinerary": "Preparing the travel itinerary",
    "evaluate_visa_and_travel_policy": "Checking travel and visa requirements",
    "submit_travel_and_visa_approval": "Preparing the travel approval",
    "search_steerco_documents": "Searching the document library",
    "share_steerco_documents": "Preparing the requested documents",
    "generate_daily_briefing": "Preparing your daily briefing",
}


def build_tool_summary(function_name: str, arguments: dict) -> str:
    if function_name == "find_optimal_meeting_slots":
        attendees = arguments.get("participant_names", [])
        if attendees:
            return f"Checking availability with {', '.join(attendees[:3])}"
    if function_name == "prepare_travel_itinerary":
        destination = arguments.get("destination_city", "").strip()
        if destination:
            return f"Planning travel to {destination}"
    if function_name == "search_steerco_documents":
        topic = arguments.get("topic", "").strip()
        if topic:
            return f"Searching documents for {topic[:72]}"
    return TOOL_SUMMARIES.get(function_name, "Working on your request")


class AdminGraphState(TypedDict):
    user_request: str
    ambient_context: str
    completed_agents: list[str]
    agent_reports: list[dict]
    next_agent: str
    routing_reason: str
    final_summary: str


def execute_worker_node(
    agent_name: str,
    system_instructions: str,
    tools_schema: list[dict],
    state: AdminGraphState,
    client: OpenAI,
    model_id: str,
    emit_telemetry: Callable[[dict], None] | None = None,
) -> dict:
    """Run a domain specialist with its strict subset of workspace tools."""
    started_at = time.perf_counter()
    messages = [
        {
            "role": "system",
            "content": (
                f"{system_instructions}\n\n"
                f"=== AMBIENT ENTERPRISE CONTEXT ===\n{build_ambient_context()}\n\n"
                f"=== COMPLETED WORK ===\n{json.dumps(state.get('agent_reports', []), indent=2)}"
            ),
        },
        {"role": "user", "content": state["user_request"]},
    ]

    summary_text = ""
    telemetry_agent = AGENT_TELEMETRY_NAMES[agent_name]
    if emit_telemetry:
        emit_telemetry({
            "agent": telemetry_agent,
            "status": "running",
            "summary": f"{SPECIALIST_AGENTS[agent_name][0]} is working",
            "artifact": None,
        })
    for _ in range(6):
        response = client.chat.completions.create(
            model=model_id,
            messages=messages,
            tools=tools_schema,
            tool_choice="auto",
            temperature=0.1,
        )
        message = response.choices[0].message
        messages.append(message)

        if not message.tool_calls:
            summary_text = message.content or f"{agent_name} completed all tool actions."
            break

        for tool_call in message.tool_calls:
            function_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)
            tool_summary = build_tool_summary(function_name, arguments)
            call_started_at = time.perf_counter()
            if emit_telemetry:
                emit_telemetry({
                    "agent": telemetry_agent,
                    "status": "running",
                    "summary": tool_summary,
                    "artifact": None,
                })
            function = TOOL_FUNCTIONS.get(function_name)
            try:
                if function is None:
                    tool_output = {"error": f"Unknown tool '{function_name}'."}
                else:
                    tool_output = function(**arguments)
            except Exception:
                if emit_telemetry:
                    emit_telemetry({
                        "agent": telemetry_agent,
                        "status": "error",
                        "summary": "The action could not be completed",
                        "artifact": None,
                    })
                raise
            call_ms = round((time.perf_counter() - call_started_at) * 1000, 1)

            current_state = get_current_state()
            current_state["tool_logs"].append({
                "step": len(current_state["tool_logs"]) + 1,
                "agent": agent_name,
                "tool": function_name,
                "args": arguments,
                "output": tool_output,
                "latency_ms": call_ms,
            })
            messages.append({
                "tool_call_id": tool_call.id,
                "role": "tool",
                "name": function_name,
                "content": json.dumps(tool_output),
            })
            if emit_telemetry:
                emit_telemetry({
                    "agent": telemetry_agent,
                    "status": "completed" if "error" not in tool_output else "error",
                    "summary": (
                        tool_summary
                        if "error" not in tool_output else "The action could not be completed"
                    ),
                    "artifact": None,
                })

    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 1)
    if emit_telemetry:
        emit_telemetry({
            "agent": telemetry_agent,
            "status": "completed",
            "summary": f"{SPECIALIST_AGENTS[agent_name][0]} finished",
            "artifact": None,
        })
    return {
        "ambient_context": build_ambient_context(),
        "completed_agents": list(state.get("completed_agents", [])) + [agent_name],
        "agent_reports": list(state.get("agent_reports", [])) + [
            {"agent": agent_name, "summary": summary_text, "latency_ms": elapsed_ms}
        ],
    }


def build_admin_langgraph(
    client: OpenAI,
    model_id: str,
    emit_telemetry: Callable[[dict], None] | None = None,
):
    """Construct the supervisor and four requested specialist agents."""

    def orchestrator_node(state: AdminGraphState) -> dict:
        started_at = time.perf_counter()
        completed = state.get("completed_agents", [])
        reports = state.get("agent_reports", [])
        choices = " | ".join((*SPECIALIST_AGENTS.keys(), "FINISH"))
        router_prompt = f"""
You are the supervisor for a company operations assistant. Route the user's request to one
specialist at a time. Available specialists:
{json.dumps(SPECIALIST_AGENTS, indent=2)}
FINISH is allowed only after every relevant specialist has completed its work.

Routing rules:
- Meeting invitations, calendar scheduling, or attendee coordination -> meeting_invite_agent.
- Trips, destinations, travel itineraries, or travel contact coordination -> travel_agent.
- SteerCo reports, decks, documents, or requests for the latest material on a topic -> steerco_documents_agent.
- Morning/daily briefings, inbox triage, task lists, follow-ups, or action-item summaries -> email_task_manager_agent.
- A request may require multiple specialists; never skip a clearly relevant domain.
- Never repeat an agent listed in COMPLETED_AGENTS: {completed}.
- When a request combines trip planning and meetings with destination contacts, route travel_agent first.
- Do not route unrelated onboarding, expense, or invoice work to these specialists.
Return only JSON: {{"next_agent":"one of {choices}","reasoning":"one sentence"}}.
"""
        response = client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": router_prompt},
                {
                    "role": "user",
                    "content": (
                        f"USER REQUEST:\n{state['user_request']}\n\n"
                        f"COMPLETED_AGENTS: {completed}\n"
                        f"REPORTS_SO_FAR: {json.dumps(reports)}"
                    ),
                },
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        decision = json.loads(response.choices[0].message.content)
        next_agent = decision.get("next_agent", "FINISH")
        reason = decision.get("reasoning", "Routing determined by supervisor.")
        if next_agent not in SPECIALIST_AGENTS and next_agent != "FINISH":
            raise ValueError(f"Supervisor selected an unsupported agent: {next_agent}")
        if next_agent in completed:
            next_agent = "FINISH"
            reason = "All relevant specialist agents have completed execution."

        current_state = get_current_state()
        current_state["routing_trace"].append({
            "hop": len(current_state["routing_trace"]) + 1,
            "from": "orchestrator",
            "to": next_agent,
            "reasoning": reason,
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        })
        return {"next_agent": next_agent, "routing_reason": reason}

    def meeting_invite_agent_node(state: AdminGraphState) -> dict:
        instructions = f"""
You are the Meeting Invite Agent. Work only on meeting scheduling and calendar invites.
Resolve group attendees, use each person's timezone and pre-scheduled calendar blocks, and book the
earliest conflict-free slot on the requested date within everyone's local work hours. Default duration
is 30 minutes. Use the ambient context for today's date and other implicit details. Draft a concise,
relevant agenda when none is supplied, and include each attendee's local meeting time in the invitation.
Call get_participant_profiles, find_optimal_meeting_slots, book_calendar_meeting, and
send_calendar_email_invite in that order. If no slot is available, explain that without inventing one.
"""
        return execute_worker_node(
            "meeting_invite_agent", instructions, MEETING_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def travel_agent_node(state: AdminGraphState) -> dict:
        instructions = """
You are the Travel Agent. Focus only on the user's business trip, destination contacts, itinerary,
visa requirements, and travel approval. Resolve the traveler from the directory. Create an itinerary
and contact coordination requests first. The workspace records a simulated itinerary-ready email to
the traveler; it does not deliver email externally. Never claim that airfare or lodging has been booked,
or that destination-contact emails were sent: that outreach is drafted for review. If no return date
is stated, use the departure date for a day trip and explicitly note that assumption. If no travel
estimate is given, do not invent one; explain that cost is needed for a budget decision. Check visa
requirements using the employee's actual citizenship. Submit an approval packet only when the user
provides an estimated cost. Include destination, dates, host/contact requests, office details, visa
documents, and any assumptions in your report.
"""
        return execute_worker_node(
            "travel_agent", instructions, TRAVEL_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def steerco_documents_agent_node(state: AdminGraphState) -> dict:
        instructions = """
You are the SteerCo Documents Agent. Identify the specific topic, search the seeded document catalog,
and share the latest matching version(s), including source, title, version, date, and link. Never
claim a document was found if the search returns no matches. When the user asks to share or provide
the material, call share_steerco_documents with the IDs returned by the search.
"""
        return execute_worker_node(
            "steerco_documents_agent", instructions, STEERCO_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def email_task_manager_agent_node(state: AdminGraphState) -> dict:
        instructions = """
You are the Email and Task Manager Agent. Generate the requested morning/daily briefing from workspace
data. Include the user's schedule, important or unread emails and their actions, pending tasks, missed
follow-ups, and a prioritized action list. Distinguish overdue items from items due today; do not
silently omit empty sections. Do not mark messages or tasks complete.
"""
        return execute_worker_node(
            "email_task_manager_agent", instructions, EMAIL_TASK_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def synthesizer_node(state: AdminGraphState) -> dict:
        started_at = time.perf_counter()
        reports = json.dumps(state.get("agent_reports", []), indent=2)
        action_records = json.dumps(get_current_state().get("tool_logs", []), indent=2)
        response = client.chat.completions.create(
            model=model_id,
            messages=[
                {
                    "role": "system",
                    "content": VOICE_ASSISTANT_PROMPT,
                },
                {
                    "role": "user",
                    "content": (
                        f"USER REQUEST:\n{state['user_request']}\n\n"
                        f"SPECIALIST REPORTS:\n{reports}\n\n"
                        f"ACTION RECORDS (source of truth):\n{action_records}"
                    ),
                },
            ],
            temperature=0.2,
        )
        current_state = get_current_state()
        current_state["routing_trace"].append({
            "hop": len(current_state["routing_trace"]) + 1,
            "from": "synthesizer",
            "to": "END",
            "reasoning": "Synthesized the completed specialist reports.",
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        })
        return {"final_summary": response.choices[0].message.content}

    builder = StateGraph(AdminGraphState)
    builder.add_node("orchestrator", orchestrator_node)
    builder.add_node("meeting_invite_agent", meeting_invite_agent_node)
    builder.add_node("travel_agent", travel_agent_node)
    builder.add_node("steerco_documents_agent", steerco_documents_agent_node)
    builder.add_node("email_task_manager_agent", email_task_manager_agent_node)
    builder.add_node("synthesizer", synthesizer_node)
    builder.add_edge(START, "orchestrator")
    builder.add_conditional_edges(
        "orchestrator",
        lambda state: state["next_agent"],
        {
            "meeting_invite_agent": "meeting_invite_agent",
            "travel_agent": "travel_agent",
            "steerco_documents_agent": "steerco_documents_agent",
            "email_task_manager_agent": "email_task_manager_agent",
            "FINISH": "synthesizer",
        },
    )
    for agent_name in SPECIALIST_AGENTS:
        builder.add_edge(agent_name, "orchestrator")
    builder.add_edge("synthesizer", END)
    return builder.compile()
