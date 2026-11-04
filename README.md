# AdminHelp

AdminHelp is an enterprise operations assistant with a React dashboard, FastAPI backend, and a LangGraph supervisor coordinating four focused specialist agents:

- **Meeting invite agent** — resolves attendees, considers pre-scheduled meetings and cross-timezone availability, books meetings, and records calendar invitations.
- **Travel agent** — prepares business itineraries, checks visa and travel-budget requirements, records an employee itinerary update, and drafts coordination requests for destination contacts.
- **SteerCo documents agent** — searches the source catalog by topic, retrieves the latest matching document version, and records shared links.
- **Email and task manager agent** — creates a daily briefing with the schedule, important emails, pending tasks, missed follow-ups, and prioritized action items.
- **Email manager** — shows meeting invitations and travel updates recorded by the agents from their perspective.

## Requirements

- Python 3.10+
- Node.js and npm
- A Groq API key (configure `GROQ_API_KEY` or enter it under dashboard **Settings**)

## Run locally

From the project root, create and activate a virtual environment and install the Python packages:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Add your Groq API key to `.env`, or enter it in the dashboard settings.

### Terminal 1 — FastAPI backend

```powershell
python -m uvicorn app:app --reload
```

### Terminal 2 — React frontend

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in Terminal 2, usually `http://localhost:5173`. Vite proxies API requests to `http://127.0.0.1:8000`.

### Production build

```powershell
cd frontend
npm install
npm run build
cd ..
python -m uvicorn app:app --reload
```

Open `http://127.0.0.1:8000`.

## Workspace data and integrations

Each browser workspace has isolated in-memory state. The seeded workspace includes an employee directory and calendars with pre-scheduled meetings, destination office contacts, travel policies, a versioned SteerCo document catalog, important emails, open tasks, and follow-up records. Resetting the workspace restores these examples; restarting the backend clears all sessions.

This repository currently provides a deterministic demo workspace, not live calendar, email, travel-booking, or document-storage integrations. The Meeting desk shows the active employee's day in their local timezone from 8:00 a.m. to 7:00 p.m., alongside all workspace meetings. Meeting invitations, employee travel updates, shared document links, briefing inputs, travel packets, and destination-contact outreach are recorded in the workspace. The Email manager labels outbound messages as demo records: no email is delivered externally. Travel contact requests are drafts for review; the app does not book flights or hotels.

Use **Settings → Reset workspace** to restore the seeded data.
