import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from admin_app.graph import VOICE_ASSISTANT_PROMPT, execute_worker_node
from admin_app.livekit_support import _server_api_url, create_room_token
from voice_agent import build_workflow_acknowledgement, workflow_intent
from admin_app.state import bind_state, create_initial_state


class TelemetryTests(unittest.TestCase):
    def test_worker_emits_running_and_completed_agent_packets(self):
        state = {
            "user_request": "Prepare a briefing",
            "agent_reports": [],
            "completed_agents": [],
        }
        message = SimpleNamespace(tool_calls=None, content="Your briefing is ready.")
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=message)]
        )
        packets = []

        with bind_state(create_initial_state()):
            result = execute_worker_node(
                "email_task_manager_agent",
                "Prepare briefings.",
                [],
                state,
                client,
                "test-model",
                packets.append,
            )

        self.assertEqual([packet["status"] for packet in packets], ["running", "completed"])
        self.assertTrue(all(packet["agent"] == "BRIEFING_AGENT" for packet in packets))
        self.assertEqual(result["agent_reports"][0]["summary"], "Your briefing is ready.")

    def test_voice_token_is_scoped_to_workspace_room(self):
        token = create_room_token(
            "session-123",
            "wss://livekit.example",
            "test-livekit-api-key-000000000000",
            "test-livekit-api-secret-000000000000000000000000",
        )

        self.assertTrue(token["room_name"].startswith("adminhelp-session-123-"))
        self.assertTrue(token["token"])

    def test_server_api_url_uses_http_for_websocket_configuration(self):
        self.assertEqual(_server_api_url("ws://127.0.0.1:7880"), "http://127.0.0.1:7880")
        self.assertEqual(_server_api_url("wss://livekit.example"), "https://livekit.example")

    def test_voice_prompt_is_written_for_speech(self):
        self.assertIn("Never use markdown", VOICE_ASSISTANT_PROMPT)
        self.assertIn("one to three spoken sentences", VOICE_ASSISTANT_PROMPT)
        self.assertIn("Never invent a completed action", VOICE_ASSISTANT_PROMPT)

    def test_workflow_acknowledgement_matches_request_domain(self):
        meeting_ack = build_workflow_acknowledgement("Schedule a meeting with Alice tomorrow")
        briefing_ack = build_workflow_acknowledgement("Prepare my morning briefing")
        briefing_with_calendar = build_workflow_acknowledgement(
            "Prepare my daily briefing, including today's calendar and action items"
        )
        ambiguous_ack = build_workflow_acknowledgement(
            "Prepare my briefing and schedule a meeting with Alice"
        )

        self.assertTrue(any(term in meeting_ack.lower() for term in ("calendar", "scheduling", "availability")))
        self.assertIn("briefing", briefing_ack.lower())
        self.assertIn("briefing", briefing_with_calendar.lower())
        self.assertNotIn("schedule", briefing_with_calendar.lower())
        self.assertEqual(workflow_intent("Prepare my daily briefing, including today's calendar"), "briefing")
        self.assertEqual(workflow_intent("Schedule a meeting with Alice"), "meeting")
        self.assertEqual(workflow_intent("Prepare my briefing and schedule a meeting"), "general")
        self.assertNotIn("checking everyone's calendars", ambiguous_ack.lower())
        self.assertNotEqual(meeting_ack, "Give me a second to take care of that.")


if __name__ == "__main__":
    unittest.main()
