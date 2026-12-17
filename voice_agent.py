"""LiveKit voice worker for the ARIA ambient assistant."""

import asyncio
import json
import os
from typing import Any, Callable

import httpx
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool, llm
from livekit.plugins import deepgram, google

from admin_app.config import fallback_model, llm_timeout_seconds, primary_model
from admin_app.graph import VOICE_ASSISTANT_PROMPT
from admin_app.livekit_support import AGENT_NAME


load_dotenv()
BACKEND_URL = os.environ.get("ARIA_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
VOICE_MODEL = os.environ.get("VOICE_GEMINI_MODEL", "").strip() or primary_model()
# The LiveKit Gemini plugin uses API v1, which has no "-latest" aliases, so the voice worker may need
# a different backup from the backend's.
VOICE_FALLBACK_MODEL = os.environ.get("VOICE_GEMINI_FALLBACK_MODEL", "").strip() or fallback_model()


def workflow_intent(request: str) -> str:
    """Classify only high-confidence workflow intent for acknowledgement copy."""
    lowered = " ".join(request.split()).lower()
    is_briefing = any(term in lowered for term in (
        "briefing",
        "morning briefing",
        "daily briefing",
        "inbox triage",
        "follow-up summary",
        "action items",
    ))
    has_explicit_meeting_action = any(term in lowered for term in (
        "schedule",
        "book",
        "invite",
        "meeting with",
        "calendar invite",
        "calendar availability",
    ))
    if is_briefing and has_explicit_meeting_action:
        return "general"
    if is_briefing:
        return "briefing"
    if has_explicit_meeting_action or any(term in lowered for term in (
        "meeting",
        "calendar",
    )):
        return "meeting"
    if any(term in lowered for term in (
        "travel",
        "trip",
        "itinerary",
        "flight",
        "visa",
        "london",
        "new york",
    )):
        return "travel"
    if any(term in lowered for term in (
        "document",
        "report",
        "roadmap",
        "steerco",
    )):
        return "documents"
    return "general"


def build_workflow_acknowledgement(request: str) -> str:
    """Create a short, request-aware acknowledgement before workspace work starts."""
    normalized = " ".join(request.split()).rstrip(".")
    lowered = normalized.lower()
    intent = workflow_intent(normalized)
    if intent == "briefing":
        phrases = (
            "I'm gathering the latest messages, tasks, and follow-ups for you.",
            "I'm pulling together your briefing and sorting the items that need attention.",
            "I'm reviewing your inbox and open work so I can give you a clear update.",
        )
    elif intent == "meeting":
        phrases = (
            "I'm checking everyone's calendars and lining up the best time for that meeting.",
            "I'm working through the scheduling details and preparing the invitation.",
            "I'm checking availability now so I can get that meeting arranged properly.",
        )
    elif intent == "travel":
        phrases = (
            "I'm pulling together the travel details and checking the requirements.",
            "I'm working through the itinerary and the important travel checks now.",
            "I'm getting the trip details organized and checking what needs attention.",
        )
    elif intent == "documents":
        phrases = (
            "I'm searching the document library for the most current material.",
            "I'm checking the latest documents and verifying the right version.",
            "I'm looking through the document library and finding the authoritative source.",
        )
    else:
        phrases = (
            "Let me check that for you.",
            "One moment while I look into that.",
            "Let me take a look.",
        )
    return phrases[sum(map(ord, lowered)) % len(phrases)]


def compact_caption_text(item: Any) -> str:
    parts = getattr(item, "content", [])
    return " ".join(
        part if isinstance(part, str) else getattr(part, "text", "")
        for part in parts
    ).strip()


class ARIAAssistant(Agent):
    def __init__(self, room_name: str, show_caption: Callable[[str], None] | None = None) -> None:
        self.room_name = room_name
        self.session_id = room_name.removeprefix("aria-")[:36]
        self.show_caption = show_caption
        super().__init__(instructions=VOICE_ASSISTANT_PROMPT)

    @function_tool()
    async def run_workspace_workflow(
        self, context: RunContext, request: str, conversation_context: str = ""
    ) -> str:
        """Look up or act on anything in the user's workspace: calendar, meetings, emails, tasks,
        follow-ups, colleagues, SteerCo documents (finding, sharing, or explaining them), travel, and
        company policy. Always use this instead of answering workspace questions from memory.

        Args:
            request: The user's request, in their own words.
            conversation_context: Optional. What words like "this document", "that meeting", or "it"
                refer to from earlier in the conversation. Leave empty if nothing needs resolving.
        """
        # Not awaited: awaiting would hold the work until the line finishes playing.
        # Kept out of the chat history: seeing its own "I'm checking..." line between the tool call
        # and the result makes the model think the work is still pending and call the tool again.
        acknowledgement = build_workflow_acknowledgement(request)
        spoken = context.session.say(acknowledgement, add_to_chat_ctx=False)
        if self.show_caption:
            # Out of the history, the line no longer raises conversation_item_added, so caption it
            # here, when it finishes playing, as before.
            spoken.add_done_callback(lambda _: self.show_caption(acknowledgement))
        payload = {
            "prompt": request,
            "room_name": self.room_name,
        }
        if conversation_context.strip():
            payload["context"] = conversation_context.strip()[:2000]
        try:
            async with httpx.AsyncClient(base_url=BACKEND_URL, timeout=240) as client:
                response = await client.post(f"/api/session/{self.session_id}/run", json=payload)
        except httpx.HTTPError as exc:
            return (
                "WORKSPACE UNAVAILABLE: the workspace service could not be reached "
                f"({type(exc).__name__}). Tell the user plainly and suggest trying again shortly."
            )
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not response.is_success:
            detail = body.get("detail") or "The workspace couldn't complete that request."
            return f"WORKSPACE PROBLEM: {detail} Tell the user this plainly; do not claim anything was done."
        summary = body.get("summary")
        if not summary:
            return "WORKSPACE PROBLEM: the request ran but returned no answer. Ask the user to try again."
        return summary


def build_voice_llm() -> llm.LLM:
    """The voice model, with the backup model taking over if it errors or stalls."""
    models = [
        google.LLM(model=name, api_key=os.environ.get("GEMINI_API_KEY", ""), temperature=0.3)
        for name in dict.fromkeys((VOICE_MODEL, VOICE_FALLBACK_MODEL))
    ]
    if len(models) == 1:
        return models[0]
    return llm.FallbackAdapter(models, attempt_timeout=llm_timeout_seconds())


server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def aria_voice(ctx: agents.JobContext) -> None:
    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="en"),
        llm=build_voice_llm(),
        tts=deepgram.TTS(model="aura-2-andromeda-en"),
    )
    room_name = ctx.room.name
    if not room_name.startswith("aria-"):
        raise ValueError("The voice agent received an invalid workspace room.")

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
            session.generate_reply(user_input=text)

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
                show_assistant_caption(text)

    def show_assistant_caption(text: str) -> None:
        asyncio.create_task(publish("voice_captions", {"speaker": "assistant", "text": text}))

    assistant = ARIAAssistant(room_name, show_caption=show_assistant_caption)
    await session.start(room=ctx.room, agent=assistant)
    await session.generate_reply(
        instructions="Greet the user briefly and offer your assistance."
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
