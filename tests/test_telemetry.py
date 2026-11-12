import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from admin_app.graph import VOICE_ASSISTANT_PROMPT, execute_worker_node
from admin_app.livekit_support import create_room_token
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

    def test_voice_prompt_is_written_for_speech(self):
        self.assertIn("Never use markdown", VOICE_ASSISTANT_PROMPT)
        self.assertIn("one to three spoken sentences", VOICE_ASSISTANT_PROMPT)


if __name__ == "__main__":
    unittest.main()
