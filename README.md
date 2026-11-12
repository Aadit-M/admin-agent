# AdminHelp

AdminHelp is a voice-first administrative assistant. A React ambient canvas connects to LiveKit; a Python LiveKit Agents worker uses Deepgram for speech recognition and synthesis, Groq for conversation, and the FastAPI/LangGraph workspace for meetings, travel, document retrieval, and briefings.

## Requirements

- Python 3.10+
- Node.js and npm
- A Groq API key
- A LiveKit project (URL, API key, and API secret)
- A Deepgram API key

## Configure and run

Create a virtual environment and install the Python packages:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `DEEPGRAM_API_KEY` in `.env`. Keep these credentials on the server; do not put them in the frontend.

### Terminal 1 — FastAPI workspace API

```powershell
python -m uvicorn app:app --reload
```

### Terminal 2 — LiveKit voice worker

```powershell
python voice_agent.py dev
```

The worker registers as `adminhelp-voice`. The API creates a room token and dispatches the worker when the browser starts a voice session.

### Terminal 3 — React frontend

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal. Allow microphone access, then select **Start Voice**. Typed messages are sent to the same LiveKit room as voice. The browser receives transient specialist telemetry over the `agent_telemetry` data channel.

## Production build

```powershell
cd frontend
npm install
npm run build
cd ..
python -m uvicorn app:app
```

Open `http://127.0.0.1:8000`. Run the LiveKit worker separately in production with the same environment variables and a process manager.

## Workspace behavior

Each browser workspace has isolated in-memory demo data. Restarting the backend clears sessions. Calendar invites, travel updates, document shares, briefing inputs, travel packets, and destination-contact outreach are recorded demo actions; no email is delivered externally, and flights or hotels are not booked.

The existing REST workflow endpoint remains available for non-voice callers. When a request includes its LiveKit room, the backend publishes running, completed, and error packets for specialist work. The voice worker speaks a short acknowledgement before awaiting a workspace action, and the conversational prompt is optimized for concise, unformatted speech.