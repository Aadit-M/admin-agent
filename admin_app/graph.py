"""LangGraph state, specialist execution, and supervisor workflow."""

import json
import logging
import time
from typing import Callable, TypedDict

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    NotFoundError,
    OpenAI,
    RateLimitError,
)
from langgraph.graph import END, START, StateGraph

from .config import fallback_model
from .schemas import (
    ASSISTANT_TOOLS_SCHEMA,
    EMAIL_TASK_TOOLS_SCHEMA,
    MEETING_TOOLS_SCHEMA,
    STEERCO_TOOLS_SCHEMA,
    TRAVEL_TOOLS_SCHEMA,
)
from .state import build_ambient_context, build_conversation_context, get_current_state
from .tools import TOOL_FUNCTIONS


logger = logging.getLogger(__name__)

ASSISTANT_AGENT = "workspace_assistant_agent"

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
    ASSISTANT_AGENT: (
        "Workspace assistant",
        (
            "Answers questions: looks up people, calendars, emails, tasks, travel records, policies, and "
            "document contents (read-only), explains documents, answers general-knowledge questions, "
            "handles small talk, and asks for clarification when a request is ambiguous."
        ),
    ),
}

SPOKEN_STYLE = """
You are AdminHelp, a sharp, discreet human executive assistant speaking through a voice interface.
Write exclusively for the ear. Use natural contractions, conversational transitions, and varied pacing.
Never use markdown, bullets, numbered lists, headings, URLs, asterisks, or raw timestamps. Say times
naturally, such as "three thirty this afternoon," rather than "15:30 IST."
Say dates unambiguously: always give a year in full ("November 2026", never "November twenty-six"),
and don't read a month and year so that it sounds like a day of the month.

Answer the question that was actually asked, first and directly. Synthesize instead of dumping
information. Mention no more than two or three items unless the user explicitly asks for every
detail. Keep standard responses to one to three spoken sentences and offer to go deeper rather than
front-loading details. Don't volunteer unrelated items the user didn't ask about.

You are speaking to the current user, so call them "you"; never refer to them by name as if they were
someone else. Offering a follow-up is optional. Only offer things AdminHelp can really do: schedule a
new meeting, plan a business trip, find, share, or explain SteerCo documents, prepare a briefing, or
look up workspace information. It cannot draft or send replies, block focus time, set reminders, edit
or cancel records, or make real bookings.
"""

GROUNDING_RULES = """
Ground every statement about the user's workspace (people, meetings, emails, tasks, documents, travel,
policies) in the records you were given. If something isn't in them, say you don't have that
information rather than guessing. Never invent a completed action, a follow-up, or an offer to
perform an action that is already complete. If an invitation is recorded as sent, say that it was
sent; do not ask whether you should send it. Be accurate about simulated actions: do not claim that
external emails, flights, or bookings were sent or completed unless the result explicitly confirms it.
Fields ending in _utc are UTC: never speak a UTC time as if it were local. Prefer local_* fields, or
convert to the user's timezone and say which timezone you mean. If a step reported an error, explain
in plain words what couldn't be done and what the user can do next.
"""

# Prompt for the LiveKit voice LLM, which decides when to call the workspace.
VOICE_ASSISTANT_PROMPT = SPOKEN_STYLE + """
How to handle requests:
- You have no workspace data of your own. For anything about the user's workspace (their calendar,
  meetings, emails, tasks, follow-ups, colleagues, documents, travel, or company policy) and for any
  action (scheduling, travel planning, finding or sharing documents, briefings), call the
  run_workspace_workflow tool. Never answer those from memory or guess.
- For general knowledge, small talk, or simple maths, answer directly and briefly. If you're not sure,
  or the answer depends on live information you can't access (news, weather, prices, today's
  real-world events), say so plainly instead of guessing.
- Pass the user's request faithfully as the tool's request argument; do not rewrite it into a
  different domain or invent a new action. If the user refers to something from earlier in the
  conversation ("this document", "that meeting", "send it to Bob"), say what it refers to in the
  context argument.
- A short acknowledgement is spoken automatically when the tool starts, so don't add another one.
- When the tool finishes, relay its answer faithfully in your own spoken words, in one to three
  spoken sentences. Don't add facts, names, numbers, or times that aren't in it. If it asks the user
  a question, ask that question. If it reports a problem, explain it simply and suggest what to try.
- Never invent a completed action, a follow-up, or an offer to perform an action that is already
  complete. Do not claim that external emails, flights, or bookings were sent or completed unless the
  result explicitly confirms it.
"""

SYNTHESIZER_PROMPT = SPOKEN_STYLE + GROUNDING_RULES + """
You are writing the final reply after specialist agents ran. Report what was done in one crisp,
reassuring sentence, then anything the user must decide or provide. The ACTION RECORDS are the
source of truth; when a report and a record disagree, trust the record.
"""

AGENT_TELEMETRY_NAMES = {
    "meeting_invite_agent": "CALENDAR_AGENT",
    "travel_agent": "TRAVEL_AGENT",
    "steerco_documents_agent": "DOCS_AGENT",
    "email_task_manager_agent": "BRIEFING_AGENT",
    ASSISTANT_AGENT: "ASSISTANT",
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
    "lookup_employees": "Looking up the directory",
    "get_calendar": "Checking the calendar",
    "get_inbox": "Checking the inbox",
    "get_tasks_and_follow_ups": "Checking tasks and follow-ups",
    "get_travel_records": "Checking travel records",
    "read_steerco_document": "Reading the document",
}

MAX_WORKER_STEPS = 6
RETRYABLE_ERRORS = (RateLimitError, APIConnectionError, APITimeoutError, InternalServerError)
RETRY_DELAYS_SECONDS = (4, 10, 20)  # Rate limits usually clear within a minute.
SERVER_ERROR_RETRY_DELAYS_SECONDS = (1, 3, 6)  # Transient 5xx / network errors clear quickly.


def _retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}
    try:
        value = headers.get("retry-after")
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


def create_completion(client: OpenAI, sleep: Callable[[float], None] = time.sleep, **kwargs):
    """Call the chat API, switching between the primary and backup model when a call fails."""
    models = list(dict.fromkeys((kwargs["model"], fallback_model())))
    attempts = len(RETRY_DELAYS_SECONDS) + 1
    attempt = 0
    model = models[0]
    while True:
        started_at = time.perf_counter()
        try:
            response = client.chat.completions.create(**{**kwargs, "model": model})
            logger.info("LLM call to %s took %.1fs", model, time.perf_counter() - started_at)
            return response
        except (*RETRYABLE_ERRORS, NotFoundError) as exc:
            attempt += 1
            other = next((name for name in models if name != model), None)
            if isinstance(exc, NotFoundError):
                # A retired or mistyped model never recovers; stop trying it.
                models.remove(model)
                if not other or attempt >= attempts:
                    raise
                next_model, delay = other, 0.5
            else:
                if attempt >= attempts:
                    raise
                next_model = other or model
                if attempt == 1 and other:
                    delay = 0.5  # The backup model hasn't failed yet, so try it right away.
                else:
                    delays = (
                        RETRY_DELAYS_SECONDS if isinstance(exc, RateLimitError)
                        else SERVER_ERROR_RETRY_DELAYS_SECONDS
                    )
                    delay = min(_retry_after_seconds(exc) or delays[attempt - 1], 30)
            logger.warning(
                "LLM call to %s failed with %s after %.1fs; trying %s in %.1fs",
                model, type(exc).__name__, time.perf_counter() - started_at, next_model, delay,
            )
            model = next_model
            sleep(delay)


def _first_message(response):
    choices = getattr(response, "choices", None) or []
    return choices[0].message if choices else None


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
    resolved_request: str
    ambient_context: str
    plan: list[str]
    completed_agents: list[str]
    agent_reports: list[dict]
    next_agent: str
    routing_reason: str
    final_summary: str


def _request_message(state: AdminGraphState) -> str:
    request = state["user_request"]
    resolved = (state.get("resolved_request") or "").strip()
    if resolved and resolved.lower() != request.strip().lower():
        return f"{request}\n\n(Interpreted using the recent conversation as: {resolved})"
    return request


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
                "If a tool returns an error, do not retry it with invented data: fix obviously wrong "
                "arguments once, otherwise explain what failed and what information is needed.\n\n"
                f"=== AMBIENT ENTERPRISE CONTEXT ===\n{build_ambient_context()}\n\n"
                f"=== COMPLETED WORK ===\n{json.dumps(state.get('agent_reports', []), indent=2)}"
            ),
        },
        {"role": "user", "content": _request_message(state)},
    ]

    summary_text = ""
    telemetry_agent = AGENT_TELEMETRY_NAMES[agent_name]
    allowed_tools = {tool["function"]["name"] for tool in tools_schema}
    if emit_telemetry:
        emit_telemetry({
            "agent": telemetry_agent,
            "status": "running",
            "summary": f"{SPECIALIST_AGENTS[agent_name][0]} is working",
            "artifact": None,
        })
    for step in range(MAX_WORKER_STEPS):
        is_last_step = step == MAX_WORKER_STEPS - 1
        request = {"model": model_id, "messages": messages, "temperature": 0.1}
        if tools_schema:
            request["tools"] = tools_schema
            # On the final step, force a written answer instead of more tool calls.
            request["tool_choice"] = "none" if is_last_step else "auto"
        message = _first_message(create_completion(client, **request))
        if message is None:
            break
        messages.append(message)

        if not message.tool_calls:
            summary_text = message.content or ""
            break

        for tool_call in message.tool_calls:
            function_name = tool_call.function.name
            try:
                arguments = json.loads(tool_call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            tool_summary = build_tool_summary(function_name, arguments)
            call_started_at = time.perf_counter()
            if emit_telemetry:
                emit_telemetry({
                    "agent": telemetry_agent,
                    "status": "running",
                    "summary": tool_summary,
                    "artifact": None,
                })
            function = TOOL_FUNCTIONS.get(function_name) if function_name in allowed_tools else None
            try:
                if function is None:
                    tool_output = {"error": f"Tool '{function_name}' is not available to this agent."}
                else:
                    tool_output = function(**arguments)
            except Exception as exc:  # Report tool failures to the agent instead of failing the run.
                logger.warning("Tool %s failed: %s", function_name, exc)
                tool_output = {"error": f"{type(exc).__name__}: {exc}"}
            call_ms = round((time.perf_counter() - call_started_at) * 1000, 1)
            failed = isinstance(tool_output, dict) and "error" in tool_output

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
                "content": json.dumps(tool_output, default=str),
            })
            if emit_telemetry:
                emit_telemetry({
                    "agent": telemetry_agent,
                    "status": "error" if failed else "completed",
                    "summary": "The action could not be completed" if failed else tool_summary,
                    "artifact": None,
                })

    if not summary_text.strip():
        summary_text = (
            f"The {SPECIALIST_AGENTS[agent_name][0].lower()} did not produce a written report. "
            "Rely only on the action records for what it did."
        )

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


def parse_plan(raw_content: str | None) -> tuple[list[str], str, str]:
    """Turn the router's JSON into a validated plan; fall back to the assistant when unclear."""
    try:
        decision = json.loads(raw_content or "{}")
    except json.JSONDecodeError:
        decision = {}
    if not isinstance(decision, dict):
        decision = {}
    raw_plan = decision.get("plan")
    if isinstance(raw_plan, str):
        raw_plan = [raw_plan]
    if not isinstance(raw_plan, list):
        raw_plan = [decision.get("next_agent")] if decision.get("next_agent") else []
    plan = []
    for agent in raw_plan:
        if agent in SPECIALIST_AGENTS and agent not in plan:
            plan.append(agent)
    reason = str(decision.get("reasoning") or "Routing determined by supervisor.")
    if not plan:
        plan = [ASSISTANT_AGENT]
        reason = "No action specialist was clearly needed, so the workspace assistant will answer."
    resolved = decision.get("resolved_request")
    return plan, reason, resolved if isinstance(resolved, str) else ""


def build_admin_langgraph(
    client: OpenAI,
    model_id: str,
    emit_telemetry: Callable[[dict], None] | None = None,
):
    """Construct the supervisor, the four action specialists, and the workspace assistant."""

    def orchestrator_node(state: AdminGraphState) -> dict:
        started_at = time.perf_counter()
        completed = state.get("completed_agents", [])
        plan = list(state.get("plan") or [])
        resolved_request = state.get("resolved_request", "")
        update: dict = {}

        if not plan:
            router_prompt = f"""
You are the dispatcher for AdminHelp, an executive assistant. Decide which specialists must run to
fully handle the user's latest request, in execution order. Available specialists:
{json.dumps(SPECIALIST_AGENTS, indent=2)}

Routing rules:
- Route to an action specialist only when the user wants that action DONE:
  - schedule, book, or send an invite for a meeting -> meeting_invite_agent
  - plan or prepare a trip, itinerary, travel contacts, or visa/travel approval -> travel_agent
  - explicitly find, retrieve, share, or send SteerCo material ("find and share", "send me the
    latest deck", "get me the report") -> steerco_documents_agent. Questions about what a document
    says, means, or changed ("tell me about", "what does it say", "explain", "what changed",
    "summarize") are NOT share requests: send them to workspace_assistant_agent only.
  - prepare a morning/daily briefing or full inbox triage -> email_task_manager_agent
- Everything else goes to workspace_assistant_agent: questions and lookups ("what's on my calendar",
  "who is Priya", "any unread emails", "what's the travel policy"), explaining or summarizing what a
  document says, general-knowledge questions, small talk and greetings, questions about what AdminHelp
  can do, requests AdminHelp cannot perform (expenses, invoices, real bookings), and anything
  ambiguous that needs a clarifying question.
- A request may need several specialists; never skip a clearly relevant one and never list one twice.
  When trip planning is combined with meetings with destination contacts, put travel_agent first.
  When an action is combined with a question ("find the roadmap and tell me what changed"), put the
  action specialist first and workspace_assistant_agent last.
- Use the RECENT CONVERSATION to interpret follow-ups such as "yes, go ahead", "send it to Bob", or
  "what about tomorrow?". Put a self-contained version of the request in resolved_request, keeping
  the user's intent exactly; never invent details that were not said.
Return only JSON: {{"plan": ["agent", ...], "resolved_request": "...", "reasoning": "one sentence"}}.
"""
            response = create_completion(
                client,
                model=model_id,
                messages=[
                    {"role": "system", "content": router_prompt},
                    {
                        "role": "user",
                        "content": (
                            f"{build_conversation_context()}\n\n"
                            f"LATEST USER REQUEST:\n{state['user_request']}"
                        ),
                    },
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
            )
            message = _first_message(response)
            plan, reason, resolved_request = parse_plan(message.content if message else None)
            update = {"plan": plan, "resolved_request": resolved_request}
        else:
            reason = "Continuing the planned specialist sequence."

        remaining = [agent for agent in plan if agent not in completed]
        next_agent = remaining[0] if remaining else "FINISH"
        if next_agent == "FINISH":
            reason = "All planned specialist agents have completed execution."

        current_state = get_current_state()
        current_state["routing_trace"].append({
            "hop": len(current_state["routing_trace"]) + 1,
            "from": "orchestrator",
            "to": next_agent,
            "reasoning": reason,
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        })
        return {**update, "next_agent": next_agent, "routing_reason": reason}

    def meeting_invite_agent_node(state: AdminGraphState) -> dict:
        instructions = f"""
You are the Meeting Invite Agent. Work only on meeting scheduling and calendar invites.
Resolve group attendees, use each person's timezone and pre-scheduled calendar blocks, and book the
earliest conflict-free slot on the requested date within everyone's local work hours. Default duration
is 30 minutes. Use the ambient context for today's date and other implicit details. Draft a concise,
relevant agenda when none is supplied, and include each attendee's local meeting time in the invitation.
Call get_participant_profiles, find_optimal_meeting_slots, book_calendar_meeting, and
send_calendar_email_invite in that order. If no slot is available, explain that without inventing one.
If an attendee is not in the directory, say so instead of inventing an email address.
"""
        return execute_worker_node(
            "meeting_invite_agent", instructions, MEETING_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def travel_agent_node(state: AdminGraphState) -> dict:
        instructions = """
You are the Travel Agent. Focus only on the user's business trip, destination contacts, itinerary,
visa requirements, and travel approval. If the destination or the departure date was not stated,
do not invent one and do not call any tools: report exactly which details are needed. When no
traveler is named, the traveler is the current user. Resolve the traveler from the directory. Create an itinerary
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
silently omit empty sections. Do not mark messages or tasks complete. Give meeting times using the
local_start field, never the UTC timestamp.
"""
        return execute_worker_node(
            "email_task_manager_agent", instructions, EMAIL_TASK_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def workspace_assistant_agent_node(state: AdminGraphState) -> dict:
        runs_alone = state.get("plan") == [ASSISTANT_AGENT]
        audience = (
            "Your reply is spoken directly to the user, so it must follow the speaking style above."
            if runs_alone else
            "Other specialists may have acted on this request (see COMPLETED WORK). Answer the "
            "question part of the request; a later step will combine your answer with their results."
        )
        instructions = SPOKEN_STYLE + GROUNDING_RULES + f"""
You are the Workspace Assistant. You answer questions, explain things, and keep the conversation
helpful. You can look things up with read-only tools; you never change anything.

How to answer:
- Workspace questions (people, calendars, meetings, emails, tasks, follow-ups, travel, policies,
  documents): always look the facts up with your tools first and answer only from what they return.
  If the records don't contain the answer, say so and mention what you can find instead.
- Explaining or summarizing a document: call read_steerco_document and explain it in plain language:
  what it is for, the key decisions, and what it means for the user. Mention if a newer version exists.
  Read the document again for every follow-up question about it; the conversation history is only a
  short summary and is not a reliable source for document details.
- Comparing versions ("what changed"): use the changes_from_previous_version field if present, and
  read the older version too. Only state differences that appear in the documents themselves.
- When explaining what something means for the user, say which parts come straight from the
  document and keep any interpretation clearly labeled and modest.
- "This document", "it", "that meeting" and similar references: resolve them with the RECENT
  CONVERSATION and MOST RECENTLY DISCUSSED DOCUMENTS. If there is nothing to resolve them to, ask
  one short clarifying question and name the two or three most likely options.
- General knowledge (facts, definitions, geography, maths, how-tos): answer directly and concisely
  from your own knowledge. If you're not confident, say so. If the answer depends on live information
  you don't have (news, weather, prices, real-world events today), say you can't check that.
- Greetings and "what can you do": be warm and brief. You can schedule meetings with conflict
  checks, plan business trips with visa and policy checks, find and share the latest SteerCo
  documents and explain them, prepare a morning briefing, and answer questions about the workspace.
- Requests nobody here can perform (expenses, invoices, real flight or hotel bookings, sending real
  external email): say clearly that you can't do that and offer the closest thing you can do.
- Only offer to take an action that one of the specialists above can actually perform.
{audience}
"""
        return execute_worker_node(
            ASSISTANT_AGENT, instructions, ASSISTANT_TOOLS_SCHEMA, state, client, model_id,
            emit_telemetry,
        )

    def synthesizer_node(state: AdminGraphState) -> dict:
        started_at = time.perf_counter()
        reports = state.get("agent_reports", [])
        current_state = get_current_state()

        if state.get("completed_agents") == [ASSISTANT_AGENT] and reports:
            # The assistant already wrote a spoken reply; skip an extra LLM call.
            current_state["routing_trace"].append({
                "hop": len(current_state["routing_trace"]) + 1,
                "from": "synthesizer",
                "to": "END",
                "reasoning": "The workspace assistant answered directly.",
                "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
            })
            return {"final_summary": reports[-1]["summary"]}

        action_records = json.dumps(current_state.get("tool_logs", []), indent=2, default=str)
        response = create_completion(
            client,
            model=model_id,
            messages=[
                {"role": "system", "content": SYNTHESIZER_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"USER REQUEST:\n{_request_message(state)}\n\n"
                        f"USER TIMEZONE: {current_state['directory'][current_state['current_user']]['timezone']}\n\n"
                        f"SPECIALIST REPORTS:\n{json.dumps(reports, indent=2)}\n\n"
                        f"ACTION RECORDS (source of truth):\n{action_records}"
                    ),
                },
            ],
            temperature=0.2,
        )
        message = _first_message(response)
        summary = (message.content if message else "") or ""
        if not summary.strip():
            summary = "I finished working on that, but I couldn't put together a summary. The details are in your workspace."
        current_state["routing_trace"].append({
            "hop": len(current_state["routing_trace"]) + 1,
            "from": "synthesizer",
            "to": "END",
            "reasoning": "Synthesized the completed specialist reports.",
            "latency_ms": round((time.perf_counter() - started_at) * 1000, 1),
        })
        return {"final_summary": summary}

    builder = StateGraph(AdminGraphState)
    builder.add_node("orchestrator", orchestrator_node)
    builder.add_node("meeting_invite_agent", meeting_invite_agent_node)
    builder.add_node("travel_agent", travel_agent_node)
    builder.add_node("steerco_documents_agent", steerco_documents_agent_node)
    builder.add_node("email_task_manager_agent", email_task_manager_agent_node)
    builder.add_node(ASSISTANT_AGENT, workspace_assistant_agent_node)
    builder.add_node("synthesizer", synthesizer_node)
    builder.add_edge(START, "orchestrator")
    builder.add_conditional_edges(
        "orchestrator",
        lambda state: state["next_agent"],
        {**{agent: agent for agent in SPECIALIST_AGENTS}, "FINISH": "synthesizer"},
    )
    for agent_name in SPECIALIST_AGENTS:
        builder.add_edge(agent_name, "orchestrator")
    builder.add_edge("synthesizer", END)
    return builder.compile()
