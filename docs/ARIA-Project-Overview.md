# ARIA — Administrative Reasoning and Intelligent automation

| | |
|---|---|
| **Document type** | Project overview and design explainer |
| **Audience** | Engineers, product owners, stakeholders and new team members who need to understand what ARIA is and how it works |
| **Product status** | Working demonstration build (version 2.0.0) running on seeded, in-memory demo data |
| **Repository** | `Aadit-M/admin-agent` |

---

## 1. Overview

ARIA is a **voice-first executive assistant**. A user talks to it (or types) the way they would talk to a human chief of staff: "Set up a meeting with Bob and Priya tomorrow", "What's on my calendar?", "Explain the latest strategy roadmap", "Plan Priya's trip to London".

Behind that single conversational surface sits a team of cooperating AI agents. A dispatcher decides who needs to act, specialists carry out the work using a fixed set of controlled tools, and the result is spoken back in short, natural sentences.

ARIA is built for the administrative work that eats an executive's day: coordinating calendars across time zones, arranging travel and visas, locating and explaining governance documents, and triaging inbox, tasks and follow-ups.

**What makes ARIA different from a generic chatbot**

- It is grounded. It answers from workspace records and says so when it does not know.
- It acts, not only answers. Meetings are booked, itineraries drafted, documents shared and briefings built.
- It is built for the ear. Replies are short, spoken-style and free of formatting.
- It is honest about its limits. It never claims to have sent real email or booked real flights.

---

## 2. Summary

| Question | Answer |
|---|---|
| What is it? | A voice-and-text AI assistant with a team of specialist agents |
| Who is it for? | Senior executives and their offices (the demo user is a VP of Engineering) |
| What can it do? | Schedule meetings, plan business travel with visa and policy checks, find, share and explain SteerCo documents, build a daily briefing, and answer questions about the workspace |
| How does the user interact? | By speaking, or by typing into an ambient web canvas |
| How is it built? | React front end, FastAPI back end, LangGraph multi-agent workflow, LiveKit real-time voice, Deepgram speech, Google Gemini language models |
| What data does it use? | A seeded, per-session, in-memory demo workspace (people, calendars, emails, tasks, documents, travel contacts and policies) |
| What does it not do? | It does not deliver real email, book real travel, or connect to live enterprise systems in this build |

---

## 3. Problem Statement

Executives and their support staff lose large amounts of time to coordination work that is individually small but collectively heavy.

**The pain points**

1. **Scheduling across time zones.** Finding a slot that respects everyone's working hours, existing meetings and local time is tedious and error-prone. A "company-wide" meeting touches people in New York, London and India at once.
2. **Travel logistics.** A single business trip involves an itinerary, local hosts, visa rules that depend on the traveller's citizenship, and a budget approval threshold. Information is scattered and easy to miss.
3. **Document hunting and comprehension.** Steering-committee material exists in several versions. People waste time finding the latest one, and still have to read it to learn what it decides or what changed.
4. **Inbox and follow-up overload.** Important emails, due tasks and missed follow-ups compete for attention, and nothing consolidates them into "what do I do first?".
5. **Context switching between tools.** Each of the above lives in a different application with its own interface.

**Why existing solutions fall short**

- Generic chatbots do not know the user's workspace and will happily invent details.
- Single-prompt assistants cannot reliably combine several jobs (travel plus meetings plus a document question) in one request.
- Typed interfaces are slow when the user is between meetings, walking or travelling.
- Assistants that overclaim ("I've booked your flight") create trust problems and real-world risk.

**The need:** a single, conversational, trustworthy assistant that can both answer questions about the workspace and carry out multi-step admin tasks, while being explicit about what it actually did.

---

## 4. Goals and Non-Goals

### Goals

- Offer one natural voice interface for the most common executive-office tasks.
- Break complex requests into the right specialist jobs automatically.
- Keep every statement about the workspace grounded in real records.
- Stay responsive in a live voice conversation.
- Stay available when an AI model is slow, rate-limited or unavailable.
- Let the user see what the system did, not just hear it.

### Non-goals (current build)

- Sending real email or calendar invitations outside the workspace.
- Booking real flights or hotels.
- Integrating with live calendar, mail or document systems.
- Persisting data across restarts or supporting multiple real users per workspace.
- Authentication, authorization and audit for production use.

---

## 5. Solution Overview

ARIA has three cooperating layers.

| Layer | Role | Technology |
|---|---|---|
| **Experience layer** | The ambient canvas the user talks to; shows captions, live agent progress, and the records ARIA creates | React, Vite, LiveKit client |
| **Voice layer** | Joins a real-time audio room, converts speech to text, decides when to call the workspace, converts replies to speech | LiveKit Agents, Deepgram (speech-to-text and text-to-speech), Gemini |
| **Workspace intelligence layer** | Plans the work, runs specialist agents with controlled tools, produces a grounded answer | FastAPI, LangGraph, Gemini via an OpenAI-compatible API |

The key design idea is a **separation of conversation from work**. The voice model only handles the conversation: it listens, speaks, and calls one tool. Everything about the user's workspace goes through that tool to the workspace layer, so the voice model never answers workspace questions from memory.

---

## 6. Architecture

### 6.1 System context

```
            +---------------------------+
            |        User (browser)     |
            |  speaks / types / reads   |
            +-------------+-------------+
                          |  WebRTC audio + data messages
                          v
                +---------+---------+
                |   LiveKit server  |   one room per voice session
                +----+---------+----+
                     |         |
        audio, data  |         |  data messages (telemetry)
                     v         ^
        +------------+---+   +-+------------------------------+
        |  Voice worker  |   |   FastAPI backend (REST)       |
        |  (LiveKit      |   |   - sessions and workspace     |
        |   Agents)      +-->|   - /run workflow endpoint     |
        |  Deepgram STT  |   |   - LiveKit token + dispatch   |
        |  Gemini voice  |   |   - serves the built front end |
        |  Deepgram TTS  |   +---------------+----------------+
        +----------------+                   |
                                             v
                                 +-----------+------------+
                                 |  LangGraph workflow    |
                                 |  dispatcher -> agents  |
                                 |  -> synthesizer        |
                                 +-----------+------------+
                                             |
                          +------------------+------------------+
                          v                                     v
                +---------+----------+              +-----------+---------+
                |  Gemini models     |              |  Workspace tools    |
                |  primary + backup  |              |  on in-memory state |
                +--------------------+              +---------------------+
```

### 6.2 Components

| Component | Source | Responsibility |
|---|---|---|
| Front end | `frontend/` | Ambient voice canvas, live captions, agent progress pill, workspace drawer, suggested prompts, mic and session controls |
| API server | `app.py` | Session lifecycle, workflow endpoint, voice token and agent dispatch, error translation, static hosting of the built front end |
| Voice worker | `voice_agent.py` | Runs the spoken conversation, calls the workspace tool, publishes captions and state to the browser |
| LiveKit support | `admin_app/livekit_support.py` | Room tokens, agent dispatch, progress telemetry to the room |
| Workflow graph | `admin_app/graph.py` | Dispatcher, specialist agents, synthesizer, prompts, model failover |
| Tools | `admin_app/tools.py`, `admin_app/schemas.py` | The deterministic actions and lookups the agents can call, and their schemas |
| Workspace state | `admin_app/state.py` | Seeded demo company data, per-request state binding, conversation memory, ambient context |
| Configuration | `admin_app/config.py` | Model names and timeout, overridable by environment |
| Demo prompts | `admin_app/scenarios.py` | Curated one-click example requests |

### 6.3 The agent workflow

Every request, whether spoken or typed, runs through the same LangGraph workflow.

```
 user request
      |
      v
 +----+-----------+   reads recent conversation, resolves "send it to Bob"
 |   Dispatcher   |   returns: ordered plan + a self-contained version of the request
 +----+-----------+
      |
      |  (repeats until every planned agent has run)
      v
 +----+------------------------------------------------------------+
 |  Meeting invite   |  Travel   |  SteerCo documents  |  Briefing  |   action specialists
 |                   Workspace assistant (answers, read-only)       |
 +----+------------------------------------------------------------+
      |
      v
 +----+-----------+   if only the assistant ran: its answer is returned as is
 |  Synthesizer   |   otherwise: merges specialist reports into one spoken reply,
 +----------------+   treating the action records as the source of truth
```

**The dispatcher** reads the latest request plus the recent conversation and decides, in a single model call, which agents must run and in what order. Its rules are explicit:

- Action specialists run only when the user wants something **done**.
- Everything else (questions, lookups, explanations, general knowledge, small talk, requests ARIA cannot perform, ambiguous requests) goes to the workspace assistant.
- A request can need several agents. Trip planning goes before meetings with destination contacts. An action combined with a question runs the action first and the assistant last.
- Questions about what a document says or what changed are never treated as share requests.

**The specialists** each have a narrow job and a restricted toolbox. An agent can only call tools in its own schema; a call to any other tool is rejected.

| Agent | Purpose | Tools it may use |
|---|---|---|
| Meeting invite agent | Resolve attendees, find the earliest conflict-free slot in everyone's local working hours, book it, send the invite | participant profiles, slot finder, calendar booking, invite sender |
| Travel agent | Build an itinerary, draft outreach to destination contacts, check visa needs by citizenship, evaluate cost against policy, prepare an approval packet | itinerary, visa and policy evaluation, approval submission |
| SteerCo documents agent | Find the authoritative latest version of a topic and share it | document search, document share |
| Email and task manager agent | Build the daily briefing | briefing generator |
| Workspace assistant | Answer questions from records, explain documents, answer general knowledge, ask clarifying questions, decline unsupported requests | read-only lookups: employees, calendar, inbox, tasks and follow-ups, travel records, document search, document reader |

**The synthesizer** writes the final spoken answer. When only the assistant ran, this step is skipped and the assistant's answer is returned directly, so a simple question costs two model calls in total (dispatch and answer).

### 6.4 A request, end to end (voice)

1. The browser asks the API for a voice token. The API creates a uniquely named LiveKit room for the workspace session and dispatches the voice worker to it.
2. The user speaks. Deepgram transcribes the speech.
3. The voice model decides whether the request concerns the workspace. If it does, it calls `run_workspace_workflow` with the user's request and, if needed, what words like "it" or "that meeting" refer to.
4. The voice worker immediately speaks a short, request-aware acknowledgement ("I'm checking everyone's calendars...") without waiting for the work to finish, then calls the backend `/run` endpoint.
5. The backend runs the workflow. As each agent starts and finishes tool calls, it publishes progress packets to the room, which the browser shows as a live status pill.
6. The answer returns to the voice worker, which restates it in one to three spoken sentences. Deepgram speaks it, and the browser shows a caption and refreshes the workspace records.

Typing works the same way. When voice is connected the text goes through the voice agent; otherwise it calls the workflow directly.

### 6.5 Reliability design

| Concern | How it is handled |
|---|---|
| A model call hangs | Each call times out after 10 seconds (configurable) |
| A model is rate-limited or erroring | The call moves to a backup model, then retries with backoff, alternating between the two |
| A model name is retired or mistyped | It is removed from the rotation for that call |
| The voice model stalls | The voice model has the same primary and backup pair via a fallback adapter |
| A tool throws an error | The error is returned to the agent as data rather than failing the run; the agent explains it in plain language |
| An agent asks for a tool it does not own | The call is refused with an error |
| Malformed tool arguments | Treated as empty arguments rather than crashing |
| Invalid or empty dispatcher output | Falls back to the workspace assistant |
| Progress updates fail to publish | Ignored; telemetry never fails the workflow |
| Backend failures | Translated into plain-language messages with appropriate status codes (rate limit, bad key, unknown model, unreachable service, unexpected error) |
| No microphone | The session still starts muted and typed commands keep working |

### 6.6 Data and state model

Each browser workspace gets its own isolated, in-memory state, created from a seed. Restarting the backend clears all sessions.

| Data set | Contents in the demo seed |
|---|---|
| Employee directory | Three people across three time zones (New York, London, Kolkata) with roles, departments, citizenship, manager, working hours and busy blocks |
| Calendar | Five pre-scheduled events on the demo date |
| Inbox | Three important emails with priority and a required action |
| Tasks and follow-ups | Three tasks (one overdue) and one missed follow-up |
| SteerCo documents | Four documents across strategy, people and finance, including two versions of the strategy roadmap, each with purpose, key points, decisions, risks, next steps and what changed |
| Travel contacts | London and New York offices with local hosts, workplace desks and recommendations |
| Policies | Travel budget review threshold of 2,500 USD and a 30-minute default meeting length |
| Generated records | Calendar events, sent messages, itineraries, coordination requests, approval packets, shared documents, briefings |
| Conversation memory | The last twelve turns and the most recently discussed documents |

All requests for one workspace are serialized with a per-session lock, and the state is bound to the running request through a context variable, so concurrent workspaces do not mix.

The demo date is fixed at 2 November 2026 so that scenarios behave consistently.

### 6.7 Technology stack

| Area | Choice |
|---|---|
| Front end | React 18, Vite, `livekit-client`, `lucide-react` |
| Back end | Python, FastAPI, Uvicorn, Pydantic |
| Agent orchestration | LangGraph |
| Language models | Google Gemini through the OpenAI-compatible endpoint; defaults `gemini-3.5-flash-lite` (primary) and `gemini-3.1-flash-lite` (backup) |
| Real-time voice | LiveKit (server, Agents framework, client SDK) |
| Speech | Deepgram nova-3 for recognition and aura-2 for synthesis |
| Testing | Python `unittest` |

---

## 7. Features

### 7.1 Voice-first interaction
- Real-time spoken conversation with live captions.
- Mic mute, session start and end, and a visible agent state (listening, thinking, speaking).
- Spoken acknowledgement while work runs, so there is never dead air.
- Typing is always available as an alternative or fallback.

### 7.2 Meeting scheduling
- Resolves people, departments or "everyone" to attendees.
- Respects each attendee's time zone, working hours and existing busy blocks.
- Proposes the earliest conflict-free slot and books it.
- Drafts an agenda when none is given and sends an invite that shows each attendee's local time.

### 7.3 Business travel planning
- Builds a day-by-day itinerary.
- Drafts outreach to local destination contacts for review.
- Determines visa type and required documents from the traveller's actual citizenship.
- Compares estimated cost against policy and routes approvals (compliant, needs cost estimate, or over cap and needing VP sign-off).
- Refuses to invent missing facts such as destination, dates or cost, and says what is needed instead.

### 7.4 Document finding, sharing and explanation
- Finds the latest version of a topic across the document catalog.
- Shares the correct latest version even if an older ID is supplied.
- Explains documents in plain language: purpose, key points, decisions, risks, next steps.
- Compares versions using the documents' own "what changed" information, and tells the user when a newer version exists.

### 7.5 Daily briefing
- Collects the day's schedule in the user's local time.
- Lists important and unread email with required actions.
- Marks tasks as overdue, due today or upcoming.
- Surfaces missed follow-ups and produces one prioritized action list.

### 7.6 Workspace question answering
- Read-only answers about people, calendars, emails, tasks, travel records and policies.
- General-knowledge answers and small talk.
- Clarifying questions when a request is ambiguous.
- Clear refusals, with the closest alternative, for things ARIA cannot do.

### 7.7 Conversation memory
- Follow-ups such as "send it to Priya" or "what changed from the previous version?" resolve correctly using recent turns and recently discussed documents.

### 7.8 Visibility into the work
- A live status pill shows which agent is working and what it is doing.
- A workspace drawer shows the records ARIA created or can see: calendar and meetings, travel, emails, morning briefings, employees and documents.
- The backend keeps a routing trace and a tool log for each run, including latency per step.

### 7.9 Guided starting points
- One-click example prompts: schedule a town hall, plan a London trip, find the SteerCo roadmap, explain the AI roadmap, prepare a morning briefing.

---

## 8. Trust, Grounding and Safety Design

ARIA's behaviour is deliberately constrained.

| Principle | How it shows up |
|---|---|
| **Grounded answers** | Agents must answer workspace questions from tool results and say "I don't have that" otherwise |
| **No invented actions** | Prompts forbid claiming an action happened unless a record confirms it; the synthesizer treats action records as the truth when they disagree with a report |
| **Honest about simulation** | Invites, itineraries, outreach and shares are recorded in the workspace; no email is delivered and no flight or hotel is booked, and ARIA says so |
| **Least privilege** | Each specialist can call only its own tools; the assistant is read-only |
| **Correct time handling** | Tools return local times, and prompts forbid speaking UTC as local time |
| **No fabrication of missing inputs** | Travel and scheduling agents report what is missing instead of guessing |
| **Secrets stay server-side** | Model, LiveKit and speech keys live in server configuration; the browser only receives a short-lived room token scoped to its own workspace room |
| **Workspace isolation** | Rooms are tied to the workspace session, and a request carrying a mismatched room is rejected |
| **Plain-language failure** | Errors are translated into messages the user can act on |

---

## 9. Benefits

**For the executive**
- Faster turnaround on routine coordination, by voice, with no tool-switching.
- Confidence that answers come from real records.
- Immediate, clear next steps through the briefing's single prioritized list.

**For the executive office and operations**
- Time zone and conflict checking done consistently rather than by hand.
- Travel policy and visa checks applied every time.
- Always pointed to the latest document version.

**For the organization**
- Less administrative drag on senior time.
- Consistent application of policy thresholds and approval routing.
- A pattern that can be extended to more domains by adding a specialist and its tools.

**For engineering**
- Clear separation between conversation, orchestration and tools makes each part testable.
- Resilient model handling reduces the impact of provider issues.
- Deterministic tools mean the facts and side effects are controlled code, not model guesses.

---

## 10. Representative Scenarios

| Scenario | What the user says | What happens |
|---|---|---|
| Company town hall | "Schedule a company-wide town hall today titled Q4 Global Strategy and AI Roadmap" | Dispatcher routes to the meeting agent, which resolves everyone, finds the earliest slot that fits New York, London and India working hours without clashing with existing meetings, books it, sends an invite with local times, and ARIA confirms in one sentence |
| Trip planning | "Prepare a trip for Priya to London, November 9 to 12, for the People Ops Summit" | Travel agent builds the itinerary, drafts outreach to the London host and workplace desk, determines the UK business visa requirement from Priya's Indian citizenship, and reports that a cost estimate is needed before an approval packet can be issued |
| Find a document | "Find and share the latest SteerCo roadmap" | Documents agent returns version 4.2 rather than the October draft and records the share |
| Explain a document | "What does the roadmap say, and what changed?" | Assistant reads the document and explains the purpose, decisions and risks, then states that the pilot budget rose from 0.9 to 1.2 million US dollars |
| Combined request | "Plan my London trip and find the roadmap" | Dispatcher orders travel first, then documents; the synthesizer merges both reports into one reply |
| Briefing | "Prepare my morning briefing" | Briefing agent assembles schedule, unread and high-priority email, overdue and due-today tasks, the missed follow-up, and a ranked action list |
| Out of scope | "Book my flight" | Assistant states that it cannot book real flights and offers to plan the itinerary instead |

---

## 11. Current Scope and Limitations

| Area | Current state |
|---|---|
| Data | Seeded demo data, in memory, cleared on backend restart |
| Users | One simulated current user per workspace |
| Integrations | None to live calendar, mail, travel or document systems |
| Actions | Recorded in the workspace only; nothing leaves the system |
| Locale | English only; fixed demo date |
| Time zones in the directory | Three people and two destination offices |
| Authentication | None; intended for local demonstration |
| Persistence | None |
| Voice stack | Depends on Gemini, Deepgram and LiveKit availability |
| Model dependence | Quality of dispatch and answers depends on the language models |

---

## 12. Future Opportunities

- **Real integrations:** connect to live calendars, mail and document repositories and replace the seeded data.
- **Real actions:** deliver invites and requests externally, with a confirmation step before anything leaves the system.
- **Identity and access:** authentication, per-user data access and audit logging.
- **Persistence:** durable storage for workspaces, history and briefings.
- **More specialists:** expenses, invoices and approvals, meeting preparation and follow-up capture.
- **Proactive behaviour:** scheduled briefings, reminders and alerts when a follow-up becomes overdue.
- **Richer evaluation:** a scenario-based test set for dispatch accuracy, grounding and answer quality.
- **Observability:** dashboards over the routing trace, tool latency and failover events that the system already records.
- **Language and region support:** additional languages, voices and regional travel and visa rules.

---

## 13. Quality and Testing

The test suite covers the behaviours the design depends on:

- **Tools:** itinerary and contact drafting, visa and budget checks by citizenship, meeting booking and invites, time-zone-aware slot finding that avoids busy blocks, latest-version document search and share, briefing completeness.
- **Routing:** invalid or empty dispatcher output falls back to the assistant; plans are de-duplicated and keep their order.
- **Resilience:** retries on rate limits, quick move to the backup model on server errors, alternation between models, dropping a missing model, and a simple question using only two model calls.
- **Safety:** tool failures reported to the agent rather than crashing, tools outside an agent's schema refused, malformed arguments tolerated.
- **Voice and telemetry:** progress packets emitted, room tokens scoped to the workspace, speech-appropriate prompts, acknowledgement matched to the request, and work not delayed by the spoken acknowledgement.
- **Document and lookup behaviour:** local times (not UTC) returned, documents read and remembered, older versions pointing to the latest, unknown documents listing what exists, employee lookup.

---

## 14. Glossary

| Term | Meaning |
|---|---|
| **ARIA** | Administrative Reasoning and Intelligent automation, the assistant |
| **Dispatcher** | The first step of the workflow that plans which agents run |
| **Specialist agent** | An agent with a narrow job and a restricted set of tools |
| **Workspace assistant** | The read-only agent that answers questions and handles everything that is not an action |
| **Synthesizer** | The final step that merges agent reports into one spoken reply |
| **Ambient context** | The date, current user, directory, document list, policies and recent conversation given to every agent |
| **SteerCo** | Steering committee; the source of the strategy, people and finance documents |
| **LiveKit** | The real-time audio and data platform connecting the browser and the voice worker |
| **Telemetry** | The live progress messages published to the browser while agents work |
| **Routing trace / tool log** | Per-run records of each routing hop and each tool call with arguments, output and latency |
| **Workspace** | One isolated, in-memory demo environment tied to a browser session |

---

## 15. Repository Map

| Path | Purpose |
|---|---|
| `app.py` | API server and static front-end hosting |
| `voice_agent.py` | Voice worker |
| `admin_app/graph.py` | Dispatcher, specialists, synthesizer, prompts, model failover |
| `admin_app/tools.py` | Workspace actions and lookups |
| `admin_app/schemas.py` | Tool definitions given to each agent |
| `admin_app/state.py` | Seed data, state binding, conversation and ambient context |
| `admin_app/livekit_support.py` | Room tokens, agent dispatch, telemetry publishing |
| `admin_app/config.py` | Model and timeout settings |
| `admin_app/scenarios.py` | Example prompts shown in the UI |
| `frontend/src/App.jsx` | Ambient voice canvas and connection logic |
| `frontend/src/WorkspaceDrawer.jsx` | Panels for calendar, travel, emails, briefings, people and documents |
| `tests/` | Unit tests for tools, routing, resilience and voice behaviour |
| `README.md` | Setup and run instructions |
