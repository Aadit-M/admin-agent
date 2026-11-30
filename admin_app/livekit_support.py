"""LiveKit room tokens, agent dispatch, and foreground telemetry."""

import asyncio
import json
import os
from uuid import uuid4

from livekit import api


AGENT_NAME = "adminhelp-voice"


def _server_api_url(url: str) -> str:
    """Convert the participant WebSocket URL to the HTTP server API URL."""
    if url.startswith("wss://"):
        return f"https://{url[6:]}"
    if url.startswith("ws://"):
        return f"http://{url[5:]}"
    return url


def livekit_configuration() -> tuple[str, str, str]:
    url = os.environ.get("LIVEKIT_URL", "").strip()
    api_key = os.environ.get("LIVEKIT_API_KEY", "").strip()
    api_secret = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    if not url or not api_key or not api_secret:
        raise RuntimeError(
            "Configure LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET to enable voice."
        )
    return url, api_key, api_secret


def create_room_token(session_id: str, url: str, api_key: str, api_secret: str) -> dict:
    room_name = f"adminhelp-{session_id}-{uuid4().hex[:10]}"
    identity = f"web-{session_id[:8]}"
    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name("AdminHelp")
        .with_grants(api.VideoGrants(
            room_join=True,
            room=room_name,
            can_publish=True,
            can_subscribe=True,
            can_publish_data=True,
        ))
        .to_jwt()
    )
    return {"url": url, "token": token, "room_name": room_name}


async def _dispatch_agent(room_name: str, url: str, api_key: str, api_secret: str) -> None:
    client = api.LiveKitAPI(_server_api_url(url), api_key, api_secret)
    try:
        await client.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(agent_name=AGENT_NAME, room=room_name)
        )
    finally:
        await client.aclose()


def dispatch_agent(room_name: str, url: str, api_key: str, api_secret: str) -> None:
    asyncio.run(_dispatch_agent(room_name, url, api_key, api_secret))


async def _publish_data(
    room_name: str,
    payload: bytes,
    url: str,
    api_key: str,
    api_secret: str,
) -> None:
    client = api.LiveKitAPI(_server_api_url(url), api_key, api_secret)
    try:
        await client.room.send_data(
            api.SendDataRequest(
                room=room_name,
                data=payload,
                kind=api.DataPacket.Kind.RELIABLE,
                topic="agent_telemetry",
            )
        )
    finally:
        await client.aclose()


def publish_telemetry(room_name: str, packet: dict) -> None:
    url, api_key, api_secret = livekit_configuration()
    payload = json.dumps(packet, separators=(",", ":")).encode("utf-8")
    asyncio.run(_publish_data(room_name, payload, url, api_key, api_secret))
