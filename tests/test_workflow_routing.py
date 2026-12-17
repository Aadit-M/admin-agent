import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from openai import InternalServerError, NotFoundError, RateLimitError

from admin_app.graph import (
    ASSISTANT_AGENT,
    build_admin_langgraph,
    create_completion,
    execute_worker_node,
    parse_plan,
)
from admin_app.state import bind_state, build_conversation_context, create_initial_state
from admin_app.tools import get_calendar, lookup_employees, read_steerco_document
from voice_agent import ARIAAssistant


def text_response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=None))])


def tool_response(name, arguments, call_id="call-1"):
    call = SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[call]))])


def run_graph(state, client, prompt):
    graph_state = {
        "user_request": prompt, "resolved_request": "", "plan": [], "ambient_context": "",
        "completed_agents": [], "agent_reports": [], "next_agent": "", "routing_reason": "",
        "final_summary": "",
    }
    final = {}
    with bind_state(state):
        for event in build_admin_langgraph(client, "test-model").stream(graph_state):
            for update in event.values():
                final.update(update)
    return final


class PlanParsingTests(unittest.TestCase):
    def test_invalid_or_empty_router_output_falls_back_to_assistant(self):
        for raw in (None, "", "not json", "[]", '{"plan": []}', '{"plan": ["unknown_agent"]}'):
            plan, _, _ = parse_plan(raw)
            self.assertEqual(plan, [ASSISTANT_AGENT], raw)

    def test_plan_is_deduplicated_and_keeps_order(self):
        plan, _, resolved = parse_plan(json.dumps({
            "plan": ["travel_agent", "meeting_invite_agent", "travel_agent"],
            "resolved_request": "Plan Priya's trip and meet Bob",
        }))
        self.assertEqual(plan, ["travel_agent", "meeting_invite_agent"])
        self.assertEqual(resolved, "Plan Priya's trip and meet Bob")

    def test_legacy_next_agent_shape_is_accepted(self):
        plan, _, _ = parse_plan('{"next_agent": "travel_agent"}')
        self.assertEqual(plan, ["travel_agent"])


class RetryTests(unittest.TestCase):
    def test_rate_limited_calls_are_retried(self):
        rate_limited = RateLimitError(
            "slow down",
            response=httpx.Response(429, request=httpx.Request("POST", "https://example.test")),
            body=None,
        )
        client = Mock()
        client.chat.completions.create.side_effect = [rate_limited, rate_limited, text_response("ok")]
        sleeps = []

        response = create_completion(client, sleep=sleeps.append, model="m", messages=[])

        self.assertEqual(response.choices[0].message.content, "ok")
        self.assertEqual(len(sleeps), 2)

    def test_rate_limit_is_raised_after_final_attempt(self):
        rate_limited = RateLimitError(
            "slow down",
            response=httpx.Response(429, request=httpx.Request("POST", "https://example.test")),
            body=None,
        )
        client = Mock()
        client.chat.completions.create.side_effect = rate_limited
        with self.assertRaises(RateLimitError):
            create_completion(client, sleep=lambda _: None, model="m", messages=[])


class FallbackTests(unittest.TestCase):
    @staticmethod
    def status_error(error_class, status):
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.test"))
        return error_class("failed", response=response, body=None)

    def run_calls(self, *outcomes):
        client = Mock()
        client.chat.completions.create.side_effect = list(outcomes)
        sleeps = []
        with patch.dict(os.environ, {"GEMINI_FALLBACK_MODEL": "backup"}):
            create_completion(client, sleep=sleeps.append, model="main", messages=[])
        return [call.kwargs["model"] for call in client.chat.completions.create.call_args_list], sleeps

    def test_server_error_moves_to_backup_model_quickly(self):
        models, sleeps = self.run_calls(self.status_error(InternalServerError, 503), text_response("ok"))
        self.assertEqual(models, ["main", "backup"])
        self.assertEqual(sleeps, [0.5])

    def test_repeated_failures_alternate_between_models(self):
        error = self.status_error(InternalServerError, 503)
        models, _ = self.run_calls(error, error, error, text_response("ok"))
        self.assertEqual(models, ["main", "backup", "main", "backup"])

    def test_missing_model_is_not_tried_again(self):
        models, _ = self.run_calls(
            self.status_error(NotFoundError, 404),
            self.status_error(InternalServerError, 503),
            text_response("ok"),
        )
        self.assertEqual(models, ["main", "backup", "backup"])


class VoiceAcknowledgementTests(unittest.IsolatedAsyncioTestCase):
    async def test_workspace_request_does_not_wait_for_the_spoken_acknowledgement(self):
        never_finishes = asyncio.get_running_loop().create_future()
        context = SimpleNamespace(session=SimpleNamespace(say=Mock(return_value=never_finishes)))
        reply = httpx.Response(200, json={"summary": "Done."})
        assistant = ARIAAssistant("aria-session-1")

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=reply)):
            result = await asyncio.wait_for(
                assistant.run_workspace_workflow(context, "What's on my calendar?"), timeout=5
            )

        self.assertEqual(result, "Done.")
        context.session.say.assert_called_once()
        # In the chat history, the acknowledgement makes the model repeat the tool call.
        self.assertIs(context.session.say.call_args.kwargs.get("add_to_chat_ctx"), False)

    async def test_acknowledgement_is_captioned_once_it_finishes_playing(self):
        playing = asyncio.get_running_loop().create_future()
        context = SimpleNamespace(session=SimpleNamespace(say=Mock(return_value=playing)))
        captions = []
        assistant = ARIAAssistant("aria-session-1", show_caption=captions.append)

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=httpx.Response(200, json={"summary": "Done."}))):
            await assistant.run_workspace_workflow(context, "Schedule a meeting with Bob")
        self.assertEqual(captions, [])

        playing.set_result(None)
        await asyncio.sleep(0)
        self.assertEqual(captions, [context.session.say.call_args.args[0]])


class GraphTests(unittest.TestCase):
    def test_general_question_uses_two_calls_and_assistant_answers_directly(self):
        client = Mock()
        client.chat.completions.create.side_effect = [
            text_response('{"plan": ["workspace_assistant_agent"], "reasoning": "General knowledge."}'),
            text_response("The capital of India is New Delhi."),
        ]
        state = create_initial_state()

        final = run_graph(state, client, "What is the capital of India?")

        self.assertEqual(final["final_summary"], "The capital of India is New Delhi.")
        self.assertEqual(client.chat.completions.create.call_count, 2)
        self.assertEqual(state["routing_trace"][-1]["reasoning"], "The workspace assistant answered directly.")

    def test_tool_failure_is_reported_to_the_agent_instead_of_failing_the_run(self):
        client = Mock()
        client.chat.completions.create.side_effect = [
            text_response('{"plan": ["travel_agent"], "reasoning": "Trip."}'),
            tool_response("prepare_travel_itinerary", {
                "employee_name": "Nobody Known", "destination_city": "London",
                "departure_date": "2026-11-09", "return_date": "2026-11-12", "trip_purpose": "Summit",
            }),
            text_response("I couldn't find that traveler in the directory."),
            text_response("I couldn't find Nobody Known in the directory, so no trip was planned."),
        ]
        state = create_initial_state()

        final = run_graph(state, client, "Plan a London trip for Nobody Known")

        self.assertIn("error", state["tool_logs"][0]["output"])
        self.assertIn("couldn't find", final["final_summary"])
        self.assertEqual(state["travel_itineraries"], [])

    def test_agent_cannot_call_tools_outside_its_schema(self):
        client = Mock()
        client.chat.completions.create.side_effect = [
            tool_response("book_calendar_meeting", {"title": "x"}),
            text_response("I can only look things up."),
        ]
        state = create_initial_state()
        graph_state = {"user_request": "Book a meeting", "agent_reports": [], "completed_agents": []}
        with bind_state(state):
            execute_worker_node(ASSISTANT_AGENT, "Answer.", [
                {"type": "function", "function": {"name": "lookup_employees", "parameters": {}}},
            ], graph_state, client, "m")

        self.assertIn("not available", state["tool_logs"][0]["output"]["error"])
        self.assertEqual(len(state["calendar_events"]), 5)

    def test_malformed_tool_arguments_do_not_crash(self):
        call = SimpleNamespace(id="c1", function=SimpleNamespace(name="get_tasks_and_follow_ups", arguments=""))
        client = Mock()
        client.chat.completions.create.side_effect = [
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[call]))]),
            text_response("You have three tasks."),
        ]
        state = create_initial_state()
        with bind_state(state):
            result = execute_worker_node(ASSISTANT_AGENT, "Answer.", [
                {"type": "function", "function": {"name": "get_tasks_and_follow_ups", "parameters": {}}},
            ], {"user_request": "tasks?", "agent_reports": [], "completed_agents": []}, client, "m")

        self.assertEqual(result["agent_reports"][0]["summary"], "You have three tasks.")
        self.assertIn("tasks", state["tool_logs"][0]["output"])


class AssistantToolTests(unittest.TestCase):
    def test_calendar_returns_local_times_not_utc(self):
        with bind_state(create_initial_state()):
            calendar = get_calendar("today")
        starts = [event["local_start"] for event in calendar["events"]]
        self.assertEqual(starts, ["Mon Nov 2, 9:00 AM EST", "Mon Nov 2, 11:00 AM EST"])

    def test_reading_a_document_returns_content_and_is_remembered(self):
        state = create_initial_state()
        with bind_state(state):
            document = read_steerco_document("AI roadmap")
            context = build_conversation_context()
        self.assertTrue(document["found"])
        self.assertEqual(document["version"], "v4.2")
        self.assertTrue(document["content"]["decisions"])
        self.assertIn("STEERCO-STRATEGY-2026-11-01", context)

    def test_reading_an_older_version_points_to_the_latest(self):
        with bind_state(create_initial_state()):
            document = read_steerco_document("STEERCO-STRATEGY-2026-10-25")
        self.assertFalse(document["is_latest_version"])
        self.assertEqual(document["latest_version"]["version"], "v4.2")

    def test_unknown_document_lists_what_is_available(self):
        with bind_state(create_initial_state()):
            document = read_steerco_document("pirate treasure map")
        self.assertFalse(document["found"])
        self.assertEqual(len(document["available_documents"]), 4)

    def test_employee_lookup(self):
        with bind_state(create_initial_state()):
            self.assertEqual(lookup_employees("Priya")["employees"][0]["role"], "HR & People Ops Lead")
            self.assertEqual(lookup_employees("")["match_count"], 3)
            self.assertEqual(lookup_employees("Zed Nobody")["match_count"], 0)


if __name__ == "__main__":
    unittest.main()
