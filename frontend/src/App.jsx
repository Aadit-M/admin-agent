import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUpRight,
  Bell,
  Building2,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock3,
  ExternalLink,
  FileText,
  KeyRound,
  LayoutDashboard,
  LoaderCircle,
  Mail,
  MapPin,
  Menu,
  MessageSquare,
  Plane,
  RotateCcw,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  Users,
  Workflow,
  X,
} from "lucide-react";

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "meetings", label: "Meeting desk", icon: CalendarDays, countKey: "calendar_events" },
  { id: "travel", label: "Travel desk", icon: Plane, countKey: "travel_itineraries" },
  { id: "emails", label: "Email manager", icon: Send, countKey: "sent_emails" },
  { id: "documents", label: "SteerCo library", icon: FileText, countKey: "shared_documents" },
  { id: "briefing", label: "Morning briefing", icon: Mail },
  { id: "people", label: "People", icon: Users, countKey: "directory" },
  { id: "architecture", label: "Agent activity", icon: Workflow },
];

const initialState = {
  demo_date: "2026-11-02",
  directory: {},
  corporate_policies: {},
  travel_contacts: {},
  document_catalog: [],
  calendar_events: [],
  sent_emails: [],
  travel_visa_requests: [],
  travel_itineraries: [],
  travel_coordination: [],
  shared_documents: [],
  important_emails: [],
  tasks: [],
  follow_ups: [],
  briefing_history: [],
  latest_briefing: null,
  routing_trace: [],
  tool_logs: [],
  last_graph_state: {},
  final_summary: null,
};

const specialistAgents = [
  { name: "Meeting invite agent", role: "Scheduling, calendar coordination, and attendee invitations.", icon: CalendarDays },
  { name: "Travel agent", role: "Itineraries, destination contacts, visa details, and approvals.", icon: Plane },
  { name: "SteerCo documents agent", role: "Authoritative sources and the latest version of requested materials.", icon: FileText },
  { name: "Email & task manager", role: "Daily briefings, priority mail, pending work, and follow-ups.", icon: Mail },
];

const chatSuggestions = [
  { label: "Prepare my morning briefing", scenario: "Prepare my morning briefing" },
  { label: "Plan Priya's London trip", scenario: "Plan Priya's London trip" },
  { label: "Find the latest SteerCo AI roadmap", scenario: "Find the latest SteerCo roadmap" },
  { label: "Schedule a meeting with the team", scenario: "Schedule a company town hall" },
];

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail || "The request could not be completed.");
  return payload;
}

function App() {
  const [sessionId, setSessionId] = useState("");
  const [workspace, setWorkspace] = useState(initialState);
  const [scenarios, setScenarios] = useState([]);
  const [activePage, setActivePage] = useState("overview");
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState([]);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("openai/gpt-oss-20b");
  const [running, setRunning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => localStorage.getItem("adminhelp-sidebar-collapsed") === "true",
  );
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const messagesEndRef = useRef(null);

  const refreshWorkspace = useCallback(async (id) => {
    const data = await api(`/api/session/${id}/state`);
    setWorkspace(data);
  }, []);

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const [scenarioData, health] = await Promise.all([api("/api/scenarios"), api("/api/health")]);
        if (!health.status) throw new Error("The API is unavailable.");
        let id = localStorage.getItem("adminhelp-session-id");
        if (id) {
          try {
            await api(`/api/session/${id}/state`);
          } catch {
            id = "";
          }
        }
        if (!id) {
          const created = await api("/api/session", { method: "POST" });
          id = created.session_id;
          localStorage.setItem("adminhelp-session-id", id);
        }
        const state = await api(`/api/session/${id}/state`);
        if (active) {
          setScenarios(scenarioData);
          setSessionId(id);
          setWorkspace(state);
          const savedMessages = localStorage.getItem(`adminhelp-messages-${id}`);
          if (savedMessages) {
            try {
              const parsedMessages = JSON.parse(savedMessages);
              if (Array.isArray(parsedMessages)) setMessages(parsedMessages);
            } catch {
              localStorage.removeItem(`adminhelp-messages-${id}`);
            }
          }
        }
      } catch (requestError) {
        if (active) setError(requestError.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    initialize();
    return () => { active = false; };
  }, []);

  const pageTitle = navigation.find((item) => item.id === activePage)?.label || "Overview";
  const briefing = workspace.latest_briefing;

  useEffect(() => {
    if (sessionId) localStorage.setItem(`adminhelp-messages-${sessionId}`, JSON.stringify(messages));
  }, [messages, sessionId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, running]);

  function toggleSidebar() {
    const collapsed = !sidebarCollapsed;
    setSidebarCollapsed(collapsed);
    localStorage.setItem("adminhelp-sidebar-collapsed", String(collapsed));
  }

  async function runWorkflow(event, instruction = prompt) {
    event?.preventDefault();
    setError("");
    setNotice("");
    if (!instruction.trim()) {
      setError("Write an instruction or choose a workflow to get started.");
      return;
    }
    setMessages((current) => [...current, { role: "user", content: instruction.trim() }]);
    setPrompt("");
    setRunning(true);
    try {
      const result = await api(`/api/session/${sessionId}/run`, {
        method: "POST",
        body: JSON.stringify({ prompt: instruction, model_id: model, api_key: apiKey || null }),
      });
      await refreshWorkspace(sessionId);
      setMessages((current) => [...current, {
        role: "assistant",
        content: result.summary || "Done. Your workspace has been updated.",
      }]);
    } catch (requestError) {
      setMessages((current) => [...current, {
        role: "assistant",
        content: `I couldn't complete that request. ${requestError.message}`,
        failed: true,
      }]);
      await refreshWorkspace(sessionId).catch(() => {});
    } finally {
      setRunning(false);
    }
  }

  function runPreset(instruction) {
    setPrompt(instruction);
    runWorkflow(undefined, instruction);
  }

  function selectSuggestion(suggestion) {
    const scenario = scenarios.find((item) => item.name === suggestion.scenario);
    setPrompt(scenario?.prompt || suggestion.label);
  }

  async function resetWorkspace() {
    if (!window.confirm("Reset this workspace and clear all activity?")) return;
    setError("");
    try {
      await api(`/api/session/${sessionId}/reset`, { method: "POST" });
      await refreshWorkspace(sessionId);
      setMessages([]);
      setNotice("Workspace restored to the seeded demo data.");
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  const openSettings = () => {
    setSettingsOpen(true);
    setError("");
  };

  return (
    <div className={`app-shell ${sidebarCollapsed ? "app-sidebar-collapsed" : ""}`}>
      <aside className={`sidebar ${sidebarCollapsed ? "sidebar-collapsed" : ""} ${mobileNavOpen ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><Sparkles size={19} /></div>
          <div><strong>AdminHelp</strong><span>OPERATIONS INTELLIGENCE</span></div>
          <button className="icon-button collapse-sidebar" onClick={toggleSidebar} aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}>{sidebarCollapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}</button>
          <button className="icon-button mobile-close" onClick={() => setMobileNavOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </div>
        <div className="workspace-switcher">
          <span className="workspace-avatar"><Building2 size={16} /></span>
          <span className="workspace-copy"><strong>Company workspace</strong><small>Operations console</small></span>
          <ChevronDown size={15} className="muted-icon" />
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="nav-list" aria-label="Main navigation">
          {navigation.map((item) => {
            const Icon = item.icon;
            const value = item.countKey ? workspace[item.countKey] : null;
            const count = Array.isArray(value) ? value.length : value ? Object.keys(value).length : 0;
            return (
              <button
                key={item.id}
                className={`nav-item ${activePage === item.id ? "nav-active" : ""}`}
                title={item.label}
                aria-label={item.label}
                onClick={() => { setActivePage(item.id); setMobileNavOpen(false); }}
              >
                <Icon size={17} strokeWidth={1.8} /><span>{item.label}</span>
                {count > 0 && <span className="nav-count">{count}</span>}
              </button>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          <div className="trust-card">
            <ShieldCheck size={16} />
            <div><strong>Policy-aware workflows</strong><small>Every action is traceable</small></div>
          </div>
          <button className="profile-button" onClick={openSettings}>
            <span className="profile-avatar">AC</span>
            <span className="profile-copy"><strong>Admin console</strong><small>Workspace settings</small></span>
            <Settings2 size={16} className="muted-icon" />
          </button>
        </div>
      </aside>

      {mobileNavOpen && <button className="mobile-backdrop" onClick={() => setMobileNavOpen(false)} aria-label="Close navigation" />}

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button sidebar-menu-toggle" onClick={() => { if (window.matchMedia("(max-width: 820px)").matches) setMobileNavOpen(true); else toggleSidebar(); }} aria-label="Toggle navigation" title="Toggle navigation">{sidebarCollapsed ? <Menu size={19} /> : <ChevronLeft size={19} />}</button>
            <div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{pageTitle}</strong></div>
          </div>
          <div className="topbar-actions">
            {activePage !== "overview" && <>
              <div className="system-status"><span className="status-dot" /> Workspace online</div>
              <button className="icon-button" onClick={() => setActivePage("briefing")} aria-label="Open morning briefing"><Bell size={17} /></button>
            </>}
            <span className="topbar-divider" />
            <button className="top-profile" onClick={openSettings}><span className="profile-avatar small-avatar">AC</span><ChevronDown size={14} /></button>
          </div>
        </header>

        <div className="page-content">
          {error && activePage !== "overview" && <div className="alert alert-error"><CircleHelp size={17} /><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}
          {notice && <div className="alert alert-success"><Check size={17} /><span>{notice}</span><button onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></div>}
          {loading ? <LoadingState /> : (
            <>
              {activePage === "overview" && (
                <OverviewPage
                  workspace={workspace}
                  scenarios={scenarios}
                  prompt={prompt}
                  running={running}
                  onPromptChange={setPrompt}
                  onRun={runWorkflow}
                  messages={messages}
                  messagesEndRef={messagesEndRef}
                  onSuggestion={selectSuggestion}
                />
              )}
              {activePage === "meetings" && <MeetingPage events={workspace.calendar_events} emails={workspace.sent_emails} directory={workspace.directory} currentUser={workspace.current_user} demoDate={workspace.demo_date} />}
              {activePage === "travel" && <TravelPage workspace={workspace} />}
              {activePage === "emails" && <EmailManagerPage emails={workspace.sent_emails || []} />}
              {activePage === "documents" && <DocumentsPage workspace={workspace} />}
              {activePage === "briefing" && <BriefingPage briefing={briefing} onRun={runPreset} running={running} />}
              {activePage === "people" && <PeoplePage workspace={workspace} />}
              {activePage === "architecture" && <ArchitecturePage workspace={workspace} />}
            </>
          )}
        </div>
      </main>

      {settingsOpen && (
        <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setSettingsOpen(false)}>
          <section className="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
            <div className="modal-heading">
              <div><div className="eyebrow">WORKSPACE CONFIGURATION</div><h2 id="settings-title">Settings</h2></div>
              <button className="icon-button" onClick={() => setSettingsOpen(false)} aria-label="Close settings"><X size={18} /></button>
            </div>
            <label className="field-label" htmlFor="model-select">Groq model</label>
            <select id="model-select" className="text-input" value={model} onChange={(event) => setModel(event.target.value)}><option value="openai/gpt-oss-20b">GPT OSS 20B</option></select>
            <label className="field-label key-label" htmlFor="api-key">Groq API key <span>Optional if configured on the server</span></label>
            <input id="api-key" className="text-input" type="password" autoComplete="off" placeholder="gsk_••••••••••••••••••••" value={apiKey} onChange={(event) => setApiKey(event.target.value)} />
            <div className="settings-hint"><KeyRound size={15} /><span>Your key is sent only to this server for workflow execution and is never saved in the browser workspace.</span></div>
            <div className="modal-footer"><button className="button button-quiet" onClick={resetWorkspace}><RotateCcw size={15} /> Reset workspace</button><button className="button button-primary" onClick={() => setSettingsOpen(false)}>Done</button></div>
          </section>
        </div>
      )}
    </div>
  );
}

function LoadingState() {
  return <div className="loading-state"><div className="loading-orb"><Sparkles size={22} /></div><h2>Preparing your workspace</h2><p>Connecting to your enterprise operations environment…</p></div>;
}

function OverviewPage({ scenarios, prompt, running, onPromptChange, onRun, messages, messagesEndRef, onSuggestion }) {
  const dateLabel = new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  return (
    <section className={`chat-page ${messages.length ? "chat-page-active" : ""}`}>
      {messages.length === 0 ? (
        <div className="chat-welcome">
          <div className="chat-welcome-mark"><Sparkles size={20} /></div>
          <div className="eyebrow">{dateLabel.toUpperCase()}</div>
          <h1>How can I help?</h1>
          <p>Ask me to coordinate a meeting, plan a trip, find a SteerCo document, or organize your day.</p>
        </div>
      ) : (
        <div className="chat-thread" aria-live="polite">
          {messages.map((message, index) => (
            <article className={`chat-message chat-${message.role} ${message.failed ? "chat-failed" : ""}`} key={`${index}-${message.role}`}>
              <div className="chat-avatar">{message.role === "assistant" ? <Sparkles size={15} /> : "AC"}</div>
              <div className="chat-message-content">
                <span className="chat-speaker">{message.role === "assistant" ? "AdminHelp" : "You"}</span>
                {message.role === "assistant"
                  ? <FormattedResponse content={message.content} />
                  : <p>{message.content}</p>}
              </div>
            </article>
          ))}
          {running && <article className="chat-message chat-assistant"><div className="chat-avatar"><Sparkles size={15} /></div><div className="chat-message-content"><span className="chat-speaker">AdminHelp</span><p className="chat-thinking"><LoaderCircle className="spin" size={14} /> Working on it…</p></div></article>}
          <div ref={messagesEndRef} />
        </div>
      )}
      <div className="chat-suggestions" aria-label="Suggested prompts">
        {chatSuggestions.map((suggestion) => (
          <button type="button" className="suggestion-chip" key={suggestion.label} onClick={() => onSuggestion(suggestion)}>
            <MessageSquare size={13} /> {suggestion.label}
          </button>
        ))}
      </div>
      <form className="chat-composer" onSubmit={onRun}>
        <label className="sr-only" htmlFor="chat-prompt">Your message</label>
        <textarea
          id="chat-prompt"
          value={prompt}
          onChange={(event) => onPromptChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              event.currentTarget.form.requestSubmit();
            }
          }}
          placeholder="Message AdminHelp…"
          rows={2}
          disabled={running}
        />
        <div className="chat-composer-footer">
          <span>Enter to send · Shift + Enter for a new line</span>
          <button className="send-button" type="submit" aria-label="Send message" disabled={running || !prompt.trim()}>
            {running ? <LoaderCircle className="spin" size={17} /> : <Send size={16} />}
          </button>
        </div>
      </form>
      <p className="chat-disclaimer">AdminHelp can make mistakes. Review important details before acting.</p>
    </section>
  );
}

function renderInlineMarkdown(text, keyPrefix) {
  const tokenPattern = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|_[^_\n]+_|~~[^~]+~~|`[^`]+`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\))/g;
  const nodes = [];
  let lastIndex = 0;
  let match;
  let key = 0;

  while ((match = tokenPattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const token = match[0];
    if (token.startsWith("**") || token.startsWith("__")) {
      nodes.push(<strong key={`${keyPrefix}-${key++}`}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("~~")) {
      nodes.push(<del key={`${keyPrefix}-${key++}`}>{token.slice(2, -2)}</del>);
    } else if (token.startsWith("*") || token.startsWith("_")) {
      nodes.push(<em key={`${keyPrefix}-${key++}`}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith("`")) {
      nodes.push(<code key={`${keyPrefix}-${key++}`}>{token.slice(1, -1)}</code>);
    } else {
      nodes.push(<a key={`${keyPrefix}-${key++}`} href={match[3]} target="_blank" rel="noreferrer">{match[2]}</a>);
    }
    lastIndex = tokenPattern.lastIndex;
  }

  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

function isMarkdownTableDivider(line) {
  return /^\s*\|?[\s:|-]+\|[\s:|-]*\|?\s*$/.test(line) && line.includes("-");
}

function parseMarkdownTableRow(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function FormattedResponse({ content }) {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index].trim();
    if (!line) {
      index += 1;
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*$/);
    if (heading) {
      const level = Math.min(heading[1].length, 3);
      blocks.push({ type: "heading", level, text: heading[2], key: index });
      index += 1;
      continue;
    }

    if (/^(?:[-*_]\s*){3,}$/.test(line)) {
      blocks.push({ type: "divider", key: index });
      index += 1;
      continue;
    }

    if (line.includes("|") && index + 1 < lines.length && isMarkdownTableDivider(lines[index + 1])) {
      const headers = parseMarkdownTableRow(line);
      index += 2;
      const rows = [];
      while (index < lines.length && lines[index].trim().includes("|")) {
        rows.push(parseMarkdownTableRow(lines[index]));
        index += 1;
      }
      blocks.push({ type: "table", headers, rows, key: index });
      continue;
    }

    const listMatch = line.match(/^[-+*]\s+(.+)$/) || line.match(/^\d+[.)]\s+(.+)$/);
    if (listMatch) {
      const ordered = /^\d+[.)]\s+/.test(line);
      const items = [];
      const start = index;
      while (index < lines.length) {
        const itemLine = lines[index].trim();
        const itemMatch = ordered
          ? itemLine.match(/^\d+[.)]\s+(.+)$/)
          : itemLine.match(/^[-+*]\s+(.+)$/);
        if (!itemMatch) break;
        items.push(itemMatch[1]);
        index += 1;
      }
      blocks.push({ type: ordered ? "ordered-list" : "unordered-list", items, key: start });
      continue;
    }

    if (line.startsWith(">")) {
      const start = index;
      const quoteLines = [];
      while (index < lines.length && lines[index].trim().startsWith(">")) {
        quoteLines.push(lines[index].trim().replace(/^>\s?/, ""));
        index += 1;
      }
      blocks.push({ type: "quote", text: quoteLines.join(" "), key: start });
      continue;
    }

    const start = index;
    const paragraphLines = [];
    while (index < lines.length) {
      const paragraphLine = lines[index].trim();
      if (!paragraphLine
        || /^(#{1,6})\s+/.test(paragraphLine)
        || /^(?:[-*_]\s*){3,}$/.test(paragraphLine)
        || /^[-+*]\s+/.test(paragraphLine)
        || /^\d+[.)]\s+/.test(paragraphLine)
        || paragraphLine.startsWith(">")) break;
      if (paragraphLine.includes("|") && index + 1 < lines.length && isMarkdownTableDivider(lines[index + 1])) break;
      paragraphLines.push(paragraphLine);
      index += 1;
    }
    blocks.push({ type: "paragraph", text: paragraphLines.join(" "), key: start });
  }

  return (
    <div className="response-content">
      {blocks.map((block) => {
        if (block.type === "heading") {
          const Heading = `h${block.level}`;
          return <Heading key={`block-${block.key}`}>{renderInlineMarkdown(block.text, `heading-${block.key}`)}</Heading>;
        }
        if (block.type === "unordered-list" || block.type === "ordered-list") {
          const List = block.type === "ordered-list" ? "ol" : "ul";
          return <List key={`block-${block.key}`}>{block.items.map((item, itemIndex) => <li key={`item-${itemIndex}`}>{renderInlineMarkdown(item, `list-${block.key}-${itemIndex}`)}</li>)}</List>;
        }
        if (block.type === "quote") {
          return <blockquote key={`block-${block.key}`}>{renderInlineMarkdown(block.text, `quote-${block.key}`)}</blockquote>;
        }
        if (block.type === "divider") return <hr key={`block-${block.key}`} />;
        if (block.type === "table") {
          return (
            <div className="response-table-wrap" key={`block-${block.key}`}>
              <table>
                <thead><tr>{block.headers.map((cell, cellIndex) => <th key={`head-${cellIndex}`}>{renderInlineMarkdown(cell, `table-head-${block.key}-${cellIndex}`)}</th>)}</tr></thead>
                <tbody>{block.rows.map((row, rowIndex) => <tr key={`row-${rowIndex}`}>{block.headers.map((_, cellIndex) => <td key={`cell-${cellIndex}`}>{renderInlineMarkdown(row[cellIndex] || "", `table-${block.key}-${rowIndex}-${cellIndex}`)}</td>)}</tr>)}</tbody>
              </table>
            </div>
          );
        }
        return <p key={`block-${block.key}`}>{renderInlineMarkdown(block.text, `paragraph-${block.key}`)}</p>;
      })}
    </div>
  );
}

function PageHeading({ eyebrow = "OPERATIONS WORKSPACE", title, subtitle, icon: Icon }) {
  return <div className="page-heading"><div className="page-heading-icon"><Icon size={20} /></div><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{subtitle}</p></div></div>;
}

function MeetingPage({ events, emails, directory, currentUser, demoDate }) {
  const invitationByTime = useMemo(() => new Map(emails.map((email) => [email.start_time_utc, email])), [emails]);
  const [calendarDate, setCalendarDate] = useState(demoDate);
  const [calendarOpen, setCalendarOpen] = useState(true);
  const employee = directory?.[currentUser];
  const userEvents = employee
    ? events.filter((event) => event.attendees.includes(employee.email))
    : [];
  const calendarLabel = new Date(`${calendarDate}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
  return (
    <section className="detail-page">
      <PageHeading title="Meeting desk" subtitle="Your calendar in local time, with an 8:00 a.m.–7:00 p.m. workday view." icon={CalendarDays} />
      <section className="calendar-card" aria-label="My calendar">
        <div className="calendar-heading">
          <div>
            <div className="eyebrow">MY CALENDAR</div>
            <h2>{employee?.name || "Workspace user"}</h2>
            <p>{employee?.timezone || "Timezone unavailable"} · {calendarLabel}</p>
          </div>
          <div className="calendar-controls">
            <label className="calendar-date-picker">
              <span className="sr-only">Choose calendar date</span>
              <CalendarDays size={15} />
              <input type="date" value={calendarDate} onChange={(event) => setCalendarDate(event.target.value)} />
            </label>
            <button
              type="button"
              className="calendar-toggle"
              aria-expanded={calendarOpen}
              aria-controls="my-day-calendar"
              onClick={() => setCalendarOpen((open) => !open)}
            >
              {calendarOpen ? "Hide calendar" : "Show calendar"}
              <ChevronDown size={15} className={calendarOpen ? "" : "calendar-toggle-collapsed"} />
            </button>
          </div>
        </div>
        {calendarOpen && (
          <div id="my-day-calendar">
            {employee ? (
              <DayCalendar events={userEvents} date={calendarDate} timezone={employee.timezone} />
            ) : <EmptyState title="Workspace user not found." detail="A calendar can't be shown until the active user is available in the directory." />}
            <div className="calendar-legend"><span /> Meetings in your calendar · displayed in your local timezone</div>
          </div>
        )}
      </section>
      <div className="section-heading subsection-heading">
        <div><h2>All workspace meetings</h2><p>Meetings across the employee directory, including pre-scheduled events</p></div>
      </div>
      <CollectionToolbar count={events.length} label="meetings" />
      {events.length ? (
        <div className="collection-list">
          {[...events].reverse().map((event) => (
            <article className="record-card" key={event.event_id}>
              <RecordHeading icon={CalendarDays} tone="blue" title={event.title} subtitle={`${event.event_id} · ${event.duration_minutes} minutes`} status={event.status} />
              <div className="record-meta">
                <span><Clock3 size={14} /> {formatDate(event.start_time_utc)}</span>
                <span><Users size={14} /> {event.attendees.length} attendees</span>
                <a href={event.meeting_link} target="_blank" rel="noreferrer">Open meeting <ExternalLink size={12} /></a>
              </div>
              <div className="meeting-local-times">
                <strong>ATTENDEE LOCAL TIMES</strong>
                {formatAttendeeLocalTimes(event, directory).map((time) => <span key={time}>{time}</span>)}
              </div>
              <div className="agenda-box"><span>MEETING AGENDA</span><p>{event.agenda}</p></div>
              <div className="attendee-list">{event.attendees.map((attendee) => <span className="email-chip" key={attendee}>{attendee}</span>)}</div>
              {invitationByTime.has(event.start_time_utc) && <div className="inline-note"><Check size={14} /> Demo invitation recorded for {invitationByTime.get(event.start_time_utc).to.length} attendees.</div>}
            </article>
          ))}
        </div>
      ) : <EmptyState title="No meetings coordinated yet." detail="Ask the meeting invite agent to find a time and record invitations." />}
    </section>
  );
}

function DayCalendar({ events, date, timezone }) {
  const hourLabels = Array.from({ length: 11 }, (_, index) => index + 8);
  const positionedEvents = events
    .map((event) => {
      const start = getLocalDateTimeParts(event.start_time_utc, timezone);
      const endDate = new Date(new Date(event.start_time_utc).getTime() + event.duration_minutes * 60_000);
      const end = getLocalDateTimeParts(endDate.toISOString(), timezone);
      if (!start || !end || start.date > date || end.date < date) return null;
      const startMinutes = start.date < date ? 0 : start.minutes;
      const endMinutes = end.date > date ? 24 * 60 : end.minutes;
      const visibleStart = Math.max(startMinutes, 8 * 60);
      const visibleEnd = Math.min(endMinutes, 19 * 60);
      if (visibleEnd <= visibleStart) return null;
      return {
        event,
        startMinutes: visibleStart,
        endMinutes: visibleEnd,
        lane: 0,
      };
    })
    .filter(Boolean)
    .sort((left, right) => left.startMinutes - right.startMinutes || left.endMinutes - right.endMinutes);

  const laneEnds = [];
  positionedEvents.forEach((item) => {
    let lane = laneEnds.findIndex((end) => end <= item.startMinutes);
    if (lane < 0) lane = laneEnds.length;
    item.lane = lane;
    laneEnds[lane] = item.endMinutes;
  });
  const laneCount = Math.max(laneEnds.length, 1);

  return (
    <div className="calendar-scroll">
      <div className="day-calendar" role="grid" aria-label={`Meetings for ${date} from 8 AM to 7 PM`}>
        <div className="calendar-hour-labels" aria-hidden="true">
          {hourLabels.map((hour) => (
            <div className="calendar-hour-label" key={hour}>{formatHour(hour)}</div>
          ))}
        </div>
        <div className="calendar-timeline">
          {positionedEvents.map(({ event, startMinutes, endMinutes, lane }) => {
            const start = new Date(event.start_time_utc);
            const end = new Date(start.getTime() + event.duration_minutes * 60_000);
            const width = 100 / laneCount;
            return (
              <article
                className="calendar-event"
                key={event.event_id}
                style={{
                  top: `${((startMinutes - 8 * 60) / (11 * 60)) * 100}%`,
                  height: `${((endMinutes - startMinutes) / (11 * 60)) * 100}%`,
                  left: `calc(${lane * width}% + 3px)`,
                  width: `calc(${width}% - 6px)`,
                }}
                title={`${event.title}: ${formatClockInZone(start, timezone)}–${formatClockInZone(end, timezone)}`}
              >
                <strong>{event.title}</strong>
                <span>{formatClockInZone(start, timezone)}–{formatClockInZone(end, timezone)}</span>
              </article>
            );
          })}
          {hourLabels.map((hour) => (
            <div className="calendar-hour-line" key={hour} style={{ top: `${((hour - 8) / 11) * 100}%` }} />
          ))}
          {positionedEvents.length === 0 && <p className="calendar-empty">No meetings on this day.</p>}
        </div>
      </div>
    </div>
  );
}

function EmailManagerPage({ emails }) {
  const meetingCount = emails.filter((email) => email.category === "MEETING").length;
  const travelCount = emails.filter((email) => email.category === "TRAVEL").length;
  return (
    <section className="detail-page">
      <PageHeading title="Email manager" subtitle="Outbound employee communication logged from the AdminHelp agents' perspective." icon={Send} />
      <div className="library-callout"><Mail size={17} /><span>Demo email activity only. Messages are recorded in this workspace and are not delivered through an external email service; destination-contact outreach remains a draft.</span></div>
      <div className="briefing-summary-grid email-summary-grid">
        <SummaryTile icon={Mail} label="Logged emails" value={emails.length} detail="demo records" />
        <SummaryTile icon={CalendarDays} label="Meeting invites" value={meetingCount} detail="calendar coordination" />
        <SummaryTile icon={Plane} label="Travel updates" value={travelCount} detail="itinerary notices" />
      </div>
      <CollectionToolbar count={emails.length} label="outbound email records" />
      {emails.length ? (
        <div className="collection-list">
          {[...emails].reverse().map((email) => (
            <article className="record-card" key={email.email_id}>
              <RecordHeading
                icon={email.category === "TRAVEL" ? Plane : Mail}
                tone={email.category === "TRAVEL" ? "amber" : "blue"}
                title={email.subject}
                subtitle={`${email.from || "AdminHelp Agent"} · ${email.email_id}`}
                status="DEMO SENT"
              />
              <div className="record-meta">
                <span><Users size={14} /> To {(email.to || []).join(", ") || "No recipients"}</span>
                <span><Clock3 size={14} /> {formatSentAt(email.sent_at)}</span>
                <span>{humanize(email.category || "email")}</span>
              </div>
              {email.local_time_breakdown && <div className="email-local-times">{email.local_time_breakdown}</div>}
              <p className="email-record-body">{email.body || email.single_paragraph_agenda}</p>
              {email.meeting_link && <div className="email-record-link"><a href={email.meeting_link} target="_blank" rel="noreferrer">Open meeting <ExternalLink size={12} /></a></div>}
            </article>
          ))}
        </div>
      ) : <EmptyState title="No outbound email activity yet." detail="Run a meeting or travel workflow to see the agent's employee-facing email records here." />}
    </section>
  );
}

function TravelPage({ workspace }) {
  const itineraries = workspace.travel_itineraries || [];
  return <section className="detail-page"><PageHeading title="Travel desk" subtitle="Trip plans, destination contacts, itinerary drafts, and visa approvals." icon={Plane} /><CollectionToolbar count={itineraries.length} label="itineraries" />{itineraries.length ? <div className="collection-list">{[...itineraries].reverse().map((trip) => <article className="record-card" key={trip.itinerary_id}><RecordHeading icon={MapPin} tone="amber" title={`${trip.employee_name} · ${trip.destination}`} subtitle={`${trip.departure_date} → ${trip.return_date} · ${trip.trip_purpose}`} status={trip.status} /><div className="itinerary-list">{trip.days.map((day) => <div className="itinerary-day" key={day.date}><span>{formatShortDate(day.date)}</span><p>{day.plan}</p></div>)}</div><div className="record-subtext"><strong>Local recommendations</strong>{trip.recommendations.map((recommendation) => <p key={recommendation}>{recommendation}</p>)}</div>{trip.coordination_requests?.length > 0 && <div className="coordination-box"><strong>Destination contact coordination</strong>{trip.coordination_requests.map((request) => <div className="contact-row" key={request.request_id}><span><Users size={14} /> {request.contact_name} <small>{request.contact_role}</small></span><StatusPill value={request.status} /></div>)}<p>Outreach is drafted in the workspace for review; no external email was sent.</p></div>}</article>)}</div> : <EmptyState title="No trips in planning." detail="Tell the travel agent where and when someone is going to prepare an itinerary and contact plan." />}{workspace.travel_visa_requests.length > 0 && <><div className="section-heading subsection-heading"><div><h2>Visa & approval packets</h2><p>Policy checks and approval routing</p></div></div><div className="collection-list">{[...workspace.travel_visa_requests].reverse().map((request) => <article className="record-card" key={request.request_id}><RecordHeading icon={ShieldCheck} tone="green" title={`${request.employee_name} · ${request.destination}`} subtitle={`${request.request_id} · ${request.visa_type}`} status={request.status} /><DataGrid items={[["Estimated cost", money(request.estimated_cost_usd)], ["Policy verdict", request.policy_verdict], ["Approver", request.routed_to_approver], ["Required documents", request.required_documents.join(", ")]]} /><p className="record-description">{request.justification_summary}</p></article>)}</div></>}</section>;
}

function DocumentsPage({ workspace }) {
  const sharedIds = new Set((workspace.shared_documents || []).flatMap((record) => record.documents.map((document) => document.document_id)));
  const latestDocuments = [...workspace.document_catalog]
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .filter((document, index, sorted) => sorted.findIndex((item) => item.topic === document.topic) === index);
  return <section className="detail-page"><PageHeading title="SteerCo library" subtitle="Authoritative source material, with latest versions surfaced first." icon={FileText} /><div className="library-callout"><Sparkles size={17} /><span>Ask for a topic in the command box. The documents agent checks the source catalog, selects the latest version, and shares the link.</span></div><CollectionToolbar count={latestDocuments.length} label="latest source documents" /><div className="collection-list">{latestDocuments.map((document) => <article className="record-card document-card" key={document.document_id}><RecordHeading icon={FileText} tone="violet" title={document.title} subtitle={`${document.source} · ${document.document_id}`} status={sharedIds.has(document.document_id) ? "SHARED" : "LATEST"} /><div className="record-meta"><span><Clock3 size={14} /> Updated {formatShortDate(document.updated_at)}</span><span>Version {document.version}</span><a href={document.url} target="_blank" rel="noreferrer">Open source <ExternalLink size={12} /></a></div><p className="record-description">{document.summary}</p></article>)}</div>{workspace.shared_documents.length > 0 && <div className="section-heading subsection-heading"><div><h2>Recently shared</h2><p>Latest source versions delivered by the documents agent</p></div></div>}{workspace.shared_documents.length > 0 && <div className="shared-list">{[...workspace.shared_documents].reverse().map((share) => <div className="shared-row" key={share.share_id}><Check size={15} /><span><strong>{share.documents.map((doc) => doc.title).join(", ")}</strong><small>Shared with {share.recipient} · {formatDate(share.shared_at)}</small></span></div>)}</div>}</section>;
}

function BriefingPage({ briefing, onRun, running }) {
  return <section className="detail-page"><PageHeading title="Morning briefing" subtitle="Schedule, important email, open work, and follow-ups in one daily view." icon={Mail} /><div className="briefing-toolbar"><span className="date-pill"><CalendarDays size={14} /> {briefing ? formatShortDate(briefing.briefing_date) : "No briefing generated"}</span><button className="button button-primary" onClick={() => onRun("Prepare my daily morning briefing for today with my schedule, important emails, pending tasks, missed follow-ups, and action items that require attention.")} disabled={running}>{running ? <><LoaderCircle className="spin" size={14} /> Preparing…</> : <><Sparkles size={14} /> Generate briefing</>}</button></div>{briefing ? <><div className="briefing-summary-grid"><SummaryTile icon={CalendarDays} label="Schedule" value={briefing.schedule.length} detail="calendar events" /><SummaryTile icon={Mail} label="Important email" value={briefing.important_emails.length} detail="needs attention" /><SummaryTile icon={Check} label="Pending tasks" value={briefing.pending_tasks.length} detail="still open" /><SummaryTile icon={Clock3} label="Missed follow-ups" value={briefing.missed_follow_ups.length} detail="overdue" /></div><div className="briefing-content-grid"><section className="briefing-section"><SectionTitle title="Today's schedule" count={briefing.schedule.length} />{briefing.schedule.length ? briefing.schedule.map((event) => <div className="brief-item" key={event.event_id}><span className="brief-item-icon"><CalendarDays size={15} /></span><span><strong>{event.title}</strong><small>{formatDate(event.start_time_utc)} · {event.attendees.length} attendees</small></span></div>) : <InlineEmpty>No calendar events scheduled.</InlineEmpty>}<SectionTitle title="Important emails" count={briefing.important_emails.length} />{briefing.important_emails.length ? briefing.important_emails.map((email) => <div className="brief-item" key={email.email_id}><span className={`priority-mark ${email.priority === "HIGH" ? "priority-high" : ""}`} /><span><strong>{email.subject}</strong><small>{email.sender} · {email.status.toLowerCase()} · {email.action}</small></span><StatusPill value={email.priority} /></div>) : <InlineEmpty>No priority email needs attention.</InlineEmpty>}</section><section className="briefing-section"><SectionTitle title="Action items" count={briefing.action_items.length} />{briefing.action_items.length ? briefing.action_items.map((item) => <div className="brief-item" key={`${item.source}-${item.id}`}><span className={`priority-mark ${item.priority === "HIGH" ? "priority-high" : ""}`} /><span><strong>{item.description}</strong><small>{item.owner || item.source} · {humanize(item.timeliness)} · due {formatShortDate(item.due_date)}</small></span><span className="source-tag">{humanize(item.source)}</span></div>) : <InlineEmpty>No open action items.</InlineEmpty>}<SectionTitle title="Missed follow-ups" count={briefing.missed_follow_ups.length} />{briefing.missed_follow_ups.length ? briefing.missed_follow_ups.map((item) => <div className="brief-item" key={item.follow_up_id}><span className="priority-mark priority-high" /><span><strong>{item.description}</strong><small>{item.owner} · overdue since {formatShortDate(item.due_date)}</small></span></div>) : <InlineEmpty>No missed follow-ups.</InlineEmpty>}</section></div></> : <EmptyState title="Your briefing is ready to generate." detail="The email and task manager agent will gather your schedule, priority emails, open tasks, and missed follow-ups." />}</section>;
}

function PeoplePage({ workspace }) {
  const employees = Object.entries(workspace.directory || {});
  return <section className="detail-page"><PageHeading title="People" subtitle="Company directory and the context used by your meeting and travel agents." icon={Users} /><div className="people-grid">{employees.map(([key, person]) => <article className="person-card" key={key}><div className="person-avatar">{initials(person.name)}</div><h3>{person.name}</h3><p>{person.role}</p><div className="person-department">{person.department}</div><div className="person-info"><span><Mail size={13} /> {person.email}</span><span><Building2 size={13} /> {person.timezone}</span><span><ShieldCheck size={13} /> Manager: {person.manager}</span><span><MapPin size={13} /> Citizenship: {person.citizenship}</span></div></article>)}</div><div className="section-heading subsection-heading"><div><h2>Operating defaults</h2><p>Current workspace policies</p></div></div><DataGrid items={Object.entries(workspace.corporate_policies || {}).map(([key, value]) => [humanize(key), key.includes("usd") ? money(value) : `${value} minutes`])} /></section>;
}

function ArchitecturePage({ workspace }) {
  const hops = workspace.routing_trace || [];
  const calls = workspace.tool_logs || [];
  const workers = new Set(hops.map((hop) => hop.to).filter((to) => to.endsWith("_agent"))).size;
  return <section className="detail-page"><PageHeading title="Agent activity" subtitle="Supervisor decisions, specialist handoffs, and auditable workspace tool calls." icon={Workflow} /><div className="architecture-stats"><Stat label="ROUTING HOPS" value={hops.length} /><Stat label="TOOL CALLS" value={calls.length} /><Stat label="SPECIALISTS USED" value={workers} /></div><div className="section-heading subsection-heading"><div><h2>Available specialists</h2><p>Focused domain agents available to the supervisor</p></div></div><div className="architecture-agent-grid">{specialistAgents.map(({ name, role, icon: Icon }) => <div className="architecture-agent" key={name}><span className="agent-mini-icon"><Icon size={16} /></span><span><strong>{name}</strong><small>{role}</small></span></div>)}</div><div className="section-heading subsection-heading"><div><h2>Supervisor routing trace</h2><p>Conditional transitions for the latest workflow run</p></div></div>{hops.length ? <div className="trace-list">{hops.map((hop) => <article className="trace-card" key={hop.hop}><div className="trace-step">{String(hop.hop).padStart(2, "0")}</div><div className="trace-main"><div><strong>{formatAgent(hop.from)}</strong><span className="trace-arrow">→</span><strong>{formatAgent(hop.to)}</strong></div><p>{hop.reasoning}</p></div><span className="trace-latency"><Clock3 size={13} /> {hop.latency_ms} ms</span></article>)}</div> : <EmptyState title="No routing activity yet." detail="Run a workflow to inspect specialist delegation." />}<div className="section-heading subsection-heading"><div><h2>Tool call telemetry</h2><p>Inputs and deterministic results from each agent</p></div></div>{calls.length ? <div className="tool-list">{[...calls].reverse().map((call) => <details className="tool-card" key={`${call.step}-${call.tool}`}><summary><span className="tool-number">{String(call.step).padStart(2, "0")}</span><span className="tool-summary"><strong>{call.tool}()</strong><small>{formatAgent(call.agent)} · {call.latency_ms} ms</small></span><ChevronDown size={15} /></summary><div className="tool-payloads"><JsonPanel title="Arguments" value={call.args} /><JsonPanel title="Result" value={call.output} /></div></details>)}</div> : <EmptyState title="No tool calls recorded." detail="Tool inputs and results will appear here after a workflow." />}<div className="context-panel"><span className="eyebrow">AMBIENT CONTEXT</span><pre>{workspace.ambient_context || "Company and source context will appear here."}</pre></div></section>;
}

function CollectionToolbar({ count, label }) {
  return <div className="collection-toolbar"><span>{count} {label}</span><span className="live-tag"><span className="status-dot" /> WORKSPACE DATA</span></div>;
}

function RecordHeading({ icon: Icon, tone = "blue", title, subtitle, status }) {
  return <div className="record-heading"><div className="record-title"><div className={`record-icon ${tone}`}><Icon size={16} /></div><div><h3>{title}</h3><span>{subtitle}</span></div></div>{status && <StatusPill value={status} />}</div>;
}

function StatusPill({ value }) {
  const normalized = (value || "").toLowerCase();
  const tone = normalized.includes("pending") || normalized.includes("draft") || normalized.includes("missed") || normalized.includes("high") || normalized.includes("override")
    ? "status-warn" : normalized.includes("confirmed") || normalized.includes("sent") || normalized.includes("shared") || normalized.includes("approved")
      ? "status-good" : "status-neutral";
  return <span className={`status-pill ${tone}`}><span />{value || "—"}</span>;
}

function DataGrid({ items }) {
  return <div className="data-grid">{items.map(([label, value]) => <div className="data-point" key={label}><span>{label}</span><strong>{value || "—"}</strong></div>)}</div>;
}

function SummaryTile({ icon: Icon, label, value, detail }) {
  return <div className="summary-tile"><span className="summary-tile-icon"><Icon size={16} /></span><strong>{value}</strong><span>{label}</span><small>{detail}</small></div>;
}

function SectionTitle({ title, count }) {
  return <div className="section-title"><h2>{title}</h2><span>{count}</span></div>;
}

function InlineEmpty({ children }) {
  return <p className="inline-empty">{children}</p>;
}

function Stat({ label, value }) {
  return <div><span>{label}</span><strong>{value}</strong></div>;
}

function JsonPanel({ title, value }) {
  return <div className="json-panel"><div className="json-title"><FileText size={13} /> {title}</div><pre>{JSON.stringify(value, null, 2)}</pre></div>;
}

function EmptyState({ title, detail }) {
  return <div className="empty-state"><div className="empty-orbit"><Sparkles size={18} /></div><h3>{title}</h3><p>{detail}</p></div>;
}

function formatAgent(agent) {
  if (agent === "END") return "Complete";
  return (agent || "").replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
}

function formatSentAt(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || "Time not recorded";
  return date.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
}

function getLocalDateTimeParts(value, timezone) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(({ type, value: partValue }) => [type, partValue]));
  return {
    date: `${values.year}-${values.month}-${values.day}`,
    minutes: Number(values.hour) * 60 + Number(values.minute),
  };
}

function formatClockInZone(date, timezone) {
  return new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: timezone,
  }).format(date);
}

function formatHour(hour) {
  const displayHour = hour % 12 || 12;
  return `${displayHour} ${hour < 12 ? "AM" : "PM"}`;
}

function formatAttendeeLocalTimes(event, directory) {
  const start = new Date(event.start_time_utc);
  if (Number.isNaN(start.getTime())) return [];
  const end = new Date(start.getTime() + event.duration_minutes * 60_000);
  return event.attendees.map((email) => {
    const employee = Object.values(directory || {}).find((person) => person.email === email);
    if (!employee?.timezone) return `${email}: ${formatDate(event.start_time_utc)}`;
    const format = (date) => new Intl.DateTimeFormat("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZone: employee.timezone,
    }).format(date);
    return `${employee.name}: ${format(start)}–${format(end)} (${employee.timezone})`;
  });
}

function formatShortDate(value) {
  const date = new Date(`${value.slice(0, 10)}T12:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function money(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
}

function humanize(value) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function initials(name) {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}

export default App;
