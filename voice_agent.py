"""LiveKit voice worker for the AdminHelp ambient assistant."""

import asyncio
import json
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool
from livekit.plugins import deepgram, groq

from admin_app.graph import VOICE_ASSISTANT_PROMPT
from admin_app.livekit_support import AGENT_NAME


load_dotenv()
BACKEND_URL = os.environ.get("ADMINHELP_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
VOICE_MODEL = os.environ.get("VOICE_GROQ_MODEL", "openai/gpt-oss-20b")


def compact_caption_text(item: Any) -> str:
    parts = getattr(item, "content", [])
    return " ".join(
        part if isinstance(part, str) else getattr(part, "text", "")
        for part in parts
    ).strip()


class AdminHelpAssistant(Agent):
    def __init__(self, room_name: str) -> None:
        self.room_name = room_name
        self.session_id = room_name.removeprefix("adminhelp-")[:36]
        super().__init__(instructions=VOICE_ASSISTANT_PROMPT)

    @function_tool()
    async def run_workspace_workflow(self, context: RunContext, request: str) -> str:
        """Run an administrative request using the workspace's specialist agents."""
        await context.session.say("Give me a second to take care of that.")
        async with httpx.AsyncClient(base_url=BACKEND_URL, timeout=180) as client:
            response = await client.post(
                f"/api/session/{self.session_id}/run",
                json={
                    "prompt": request,
                    "model_id": "openai/gpt-oss-20b",
                    "room_name": self.room_name,
                },
            )
        if not response.is_success:
            detail = response.json().get("detail", "The workspace action failed.")
            raise RuntimeError(detail)
        summary = response.json().get("summary")
        if not summary:
            raise RuntimeError("The workspace action completed without a spoken summary.")
        return summary


server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def adminhelp_voice(ctx: agents.JobContext) -> None:
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="en"),
        llm=groq.LLM(model=VOICE_MODEL, temperature=0.3),
        tts=deepgram.TTS(model="aura-2-andromeda-en"),
    )
    room_name = ctx.room.name
    if not room_name.startswith("adminhelp-"):
        raise ValueError("The voice agent received an invalid workspace room.")
    assistant = AdminHelpAssistant(room_name)

    async def publish(topic: str, packet: dict) -> None:
        payload = json.dumps(packet, separators=(",", ":")).encode("utf-8")
        await ctx.room.local_participant.publish_data(
            payload,
            reliable=True,
            topic=topic,
        )

    @ctx.room.on("data_received")
    def on_data_received(packet: Any) -> None:
        if packet.topic != "voice_text":
            return
        message = json.loads(packet.data.decode("utf-8"))
        text = message.get("text", "").strip()
        if text:
            asyncio.create_task(session.generate_reply(user_input=text))

    @session.on("agent_state_changed")
    def on_agent_state_changed(event: Any) -> None:
        state = str(getattr(event, "new_state", "listening")).split(".")[-1].lower()
        state_map = {
            "idle": "listening",
            "listening": "listening",
            "thinking": "thinking",
            "speaking": "speaking",
            "initializing": "connecting",
        }
        asyncio.create_task(publish("agent_state", {"state": state_map.get(state, "listening")}))

    @session.on("user_input_transcribed")
    def on_user_input_transcribed(event: Any) -> None:
        transcript = getattr(event, "transcript", "")
        if transcript:
            asyncio.create_task(publish(
                "voice_captions",
                {"speaker": "user", "text": transcript},
            ))

    @session.on("conversation_item_added")
    def on_conversation_item_added(event: Any) -> None:
        item = getattr(event, "item", None)
        if getattr(item, "role", "") == "assistant":
            text = compact_caption_text(item)
            if text:
                asyncio.create_task(publish(
                    "voice_captions",
                    {"speaker": "assistant", "text": text},
                ))

    await session.start(room=ctx.room, agent=assistant)
    await session.generate_reply(
        instructions="Greet the user briefly and offer your assistance."
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
