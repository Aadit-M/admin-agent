# ARIA

ARIA (Administrative Reasoning and Intelligent automation) is a voice-first administrative assistant. A React ambient canvas connects to LiveKit; a Python LiveKit Agents worker uses Deepgram for speech recognition and synthesis, Gemini for conversation, and the FastAPI/LangGraph workspace for meetings, travel, document retrieval, and briefings.

## Requirements

- Python 3.10+
- Node.js and npm
- A Gemini API key
- Docker Desktop for local LiveKit, or a LiveKit project for cloud use
- A Deepgram API key

## Configure and run

Create a virtual environment and install the Python packages:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GEMINI_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `DEEPGRAM_API_KEY` in `.env`. Keep these credentials on the server; do not put them in the frontend.

For local Docker development, use a local LiveKit server instead of LiveKit Cloud:

```env
LIVEKIT_URL=ws://127.0.0.1:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=<a local secret of at least 32 characters>
```

The local API key and secret are only used by your local LiveKit server to sign
tokens; they are not LiveKit Cloud credentials and are not rate-limited by
LiveKit Cloud. The secret in `.env` must exactly match the secret passed to the
Docker container. Gemini and Deepgram keys are still required because the
current voice worker uses those services for the LLM, speech recognition, and
speech synthesis.

### Start the local stack

This local setup is intended for a browser running on the same computer. It
uses `127.0.0.1` for LiveKit's advertised WebRTC address, so it does not
depend on a changing Wi-Fi IP. Start Docker Desktop, then run:

```powershell
.\start_local.ps1
```

The script creates `aria-livekit` once, reuses it on later runs, reads
`LIVEKIT_API_SECRET` without modifying `.env`, and starts LiveKit, FastAPI, the
voice worker, and Vite. It publishes signaling on port `7880`, WebRTC TCP on
`7881`, and WebRTC UDP on `7882`.

Open `http://localhost:5173/`, allow microphone access, and select
**Start Voice**. Stop the local stack with:

```powershell
.\stop_local.ps1
```

If the worker enters a 16-attempt retry loop, check that the Docker
container is running and that its `LIVEKIT_KEYS` secret exactly matches
`LIVEKIT_API_SECRET` in `.env`. A `401 token signature is invalid` message
indicates a credential mismatch. If the browser reports `Requested device not
found`, enable microphone access or connect a microphone. The voice room can
still start without an input device; the microphone will remain muted and
typed commands will continue to work.

## Production build

```powershell
cd frontend
npm install
npm run build
cd ..
python -m uvicorn app:app
```

Open `http://127.0.0.1:8000`. Run the LiveKit worker separately in production with the same environment variables and a process manager.

## How requests are handled

A dispatcher reads each request (with the recent conversation) and plans, in one call, which agents run:

- **Action specialists** run only when you ask for something to be done: the meeting invite agent, travel agent, SteerCo documents agent (find/share), and email and task manager agent (morning briefing).
- **Workspace assistant** handles everything else. It answers questions about people, calendars, email, tasks, travel and policies using read-only lookups, and it explains documents from their content. It also answers general-knowledge questions, handles small talk, and asks a clarifying question when a request is ambiguous ("What does this document mean?" with no document in context). It says so when it can't do something or has no live data.

When only the assistant runs, its answer is returned directly (two LLM calls in total). The backend keeps the last few turns and recently discussed documents per workspace, so follow-ups like "send it to Priya" or "what changed from the previous version?" resolve correctly. LLM calls time out after 10 seconds. A failed call moves to a backup model, then retries with backoff, alternating between the two. The models and timeout can be changed in `.env` with `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), `GEMINI_FALLBACK_MODEL` (default `gemini-flash-lite-latest`) and `GEMINI_TIMEOUT_SECONDS`; `VOICE_GEMINI_MODEL` and `VOICE_GEMINI_FALLBACK_MODEL` override the main and backup models for voice only. The voice worker's Gemini plugin can't use `-latest` model names, so `.env.example` sets `VOICE_GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite`. A failing tool is reported back to the agent instead of failing the run, and remaining failures produce plain-language messages.

## Workspace behavior

Each browser workspace has isolated in-memory demo data. Restarting the backend clears sessions. Calendar invites, travel updates, document shares, briefing inputs, travel packets, and destination-contact outreach are recorded demo actions; no email is delivered externally, and flights or hotels are not booked.

The existing REST workflow endpoint remains available for non-voice callers. When a request includes its LiveKit room, the backend publishes running, completed, and error packets for specialist work. The voice worker speaks a short acknowledgement before awaiting a workspace action, and the conversational prompt is optimized for concise, unformatted speech.