import { useEffect, useRef, useState } from "react";
import {
  CalendarDays,
  ChevronDown,
  FileText,
  Mail,
  Plane,
  Users,
  X,
} from "lucide-react";

const PANELS = [
  { id: "calendar", label: "Calendar & meetings", icon: CalendarDays, count: (data) => data.calendar_events?.length || 0 },
  { id: "travel", label: "Travel", icon: Plane, count: (data) => data.travel_itineraries?.length || 0 },
  { id: "emails", label: "Emails", icon: Mail, count: (data) => (data.sent_emails?.length || 0) + (data.important_emails?.length || 0) },
  { id: "briefing", label: "Morning briefings", icon: FileText, count: (data) => data.briefing_history?.length || 0 },
  { id: "people", label: "Employees", icon: Users, count: (data) => Object.keys(data.directory || {}).length },
  { id: "documents", label: "Documents", icon: FileText, count: (data) => data.shared_documents?.length || 0 },
];

const EMPTY_WORKSPACE = {
  demo_date: "",
  directory: {},
  calendar_events: [],
  sent_emails: [],
  important_emails: [],
  travel_itineraries: [],
  travel_coordination: [],
  travel_visa_requests: [],
  briefing_history: [],
  latest_briefing: null,
  shared_documents: [],
};

function localEventTime(event, employee) {
  const start = new Date(event.start_time_utc);
  const end = new Date(start.getTime() + Number(event.duration_minutes || 0) * 60_000);
  const formatter = new Intl.DateTimeFormat("en", {
    timeZone: employee.timezone,
    hour: "numeric",
    minute: "2-digit",
  });
  return `${formatter.format(start)}–${formatter.format(end)}`;
}

function displayDate(value, options = { weekday: "short", month: "short", day: "numeric" }) {
  if (!value) return "Date not set";
  return new Intl.DateTimeFormat("en", { ...options, timeZone: "UTC" })
    .format(new Date(`${value.slice(0, 10)}T12:00:00Z`));
}

function localDate(value, timezone) {
  return new Intl.DateTimeFormat("en", {
    timeZone: timezone,
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(new Date(value));
}

function employeeForEmail(workspace, email) {
  return Object.values(workspace.directory).find((employee) => employee.email === email);
}

function attendeesForEvent(event, workspace) {
  return (event.attendees || []).map((email) => ({
    email,
    employee: employeeForEmail(workspace, email),
  }));
}

function meetingEmailForEvent(event, workspace) {
  return workspace.sent_emails.find((email) =>
    email.category === "MEETING" && email.start_time_utc === event.start_time_utc);
}

function PanelHeading({ eyebrow, title, detail, onClose }) {
  return (
    <div className="drawer-heading">
      <div>
        <div className="drawer-eyebrow">{eyebrow}</div>
        <h2>{title}</h2>
        <p>{detail}</p>
      </div>
      <button className="drawer-close" onClick={onClose} aria-label="Close workspace panel">
        <X size={17} />
      </button>
    </div>
  );
}

function EmptyState({ children }) {
  return <p className="drawer-empty">{children}</p>;
}

function Disclosure({ title, meta, children, open = false }) {
  return (
    <details className="drawer-disclosure" open={open}>
      <summary>
        <span className="disclosure-copy">
          <strong>{title}</strong>
          {meta && <small>{meta}</small>}
        </span>
        <ChevronDown size={15} className="disclosure-chevron" />
      </summary>
      <div className="disclosure-body">{children}</div>
    </details>
  );
}

function CalendarPanel({ workspace, onClose }) {
  const [day, setDay] = useState(workspace.demo_date || "");
  useEffect(() => {
    if (workspace.demo_date) setDay(workspace.demo_date);
  }, [workspace.demo_date]);

  const events = workspace.calendar_events
    .filter((event) => !day || event.start_time_utc?.startsWith(day))
    .sort((left, right) => left.start_time_utc.localeCompare(right.start_time_utc));

  return (
    <>
      <PanelHeading
        eyebrow="SCHEDULE"
        title="Calendar & meetings"
        detail="Bookings, attendee local times, and their invite records."
        onClose={onClose}
      />
      <label className="drawer-date-label" htmlFor="calendar-day">DAY</label>
      <input id="calendar-day" className="drawer-date-input" type="date" value={day} onChange={(event) => setDay(event.target.value)} />
      <div className="drawer-list">
        {events.length ? events.map((event) => {
          const attendees = attendeesForEvent(event, workspace);
          const invite = meetingEmailForEvent(event, workspace);
          const localEmployee = attendees.find(({ employee }) => employee)?.employee;
          return (
            <Disclosure
              key={event.event_id}
              title={event.title}
              meta={`${localEmployee ? localDate(event.start_time_utc, localEmployee.timezone) : displayDate(event.start_time_utc)} · ${localEventTime(event, localEmployee || { timezone: "UTC" })} ${localEmployee?.timezone || "UTC"} · ${attendees.map(({ employee, email }) => employee?.name || email).join(", ")}`}
            >
              <div className="record-facts">
                <span>STATUS</span><strong>{event.status || "Scheduled"}</strong>
                <span>DURATION</span><strong>{event.duration_minutes} minutes</strong>
              </div>
              <div className="timezone-list">
                {attendees.map(({ email, employee }) => (
                  <div className="timezone-row" key={email}>
                    <span>{employee?.name || email}</span>
                    <strong>{employee ? localEventTime(event, employee) : "Local time unavailable"}</strong>
                    {employee && <small>{employee.timezone.replaceAll("_", " ")}</small>}
                  </div>
                ))}
              </div>
              {event.agenda && <p className="drawer-copy">{event.agenda}</p>}
              {event.meeting_link && <a className="drawer-link" href={event.meeting_link} target="_blank" rel="noreferrer">Open meeting link</a>}
              {invite ? (
                <EmailRecord email={invite} label="SAMPLE INVITE" />
              ) : (
                <p className="drawer-note">No invite email is recorded for this event.</p>
              )}
            </Disclosure>
          );
        }) : <EmptyState>No meetings on this day.</EmptyState>}
      </div>
      <p className="drawer-footnote">These are workspace records. Email is not delivered externally.</p>
    </>
  );
}

function EmailRecord({ email, label = "SAMPLE EMAIL" }) {
  const recipients = Array.isArray(email.to) ? email.to.join(", ") : email.to;
  return (
    <div className="email-record">
      <div className="email-record-label">{label} · WORKSPACE RECORD</div>
      <div className="email-field"><span>FROM</span><strong>{email.from || email.sender || "AdminHelp"}</strong></div>
      <div className="email-field"><span>TO</span><strong>{recipients || "Not specified"}</strong></div>
      <div className="email-field"><span>SUBJECT</span><strong>{email.subject}</strong></div>
      {email.local_time_breakdown && <div className="email-field"><span>LOCAL TIME</span><strong>{email.local_time_breakdown}</strong></div>}
      <p>{email.body || email.action}</p>
      {email.meeting_link && <a className="drawer-link" href={email.meeting_link} target="_blank" rel="noreferrer">Meeting link</a>}
    </div>
  );
}

function EmailPanel({ workspace, onClose }) {
  const sent = [...workspace.sent_emails].reverse();
  const inbox = [...workspace.important_emails].sort((a, b) => a.status.localeCompare(b.status));
  return (
    <>
      <PanelHeading
        eyebrow="MESSAGES"
        title="Emails"
        detail="Sample sent messages and seeded inbox items, together in one place."
        onClose={onClose}
      />
      <div className="drawer-list">
        <Disclosure title="Sent & drafted" meta={`${sent.length} workspace record${sent.length === 1 ? "" : "s"}`} open>
          {sent.length ? sent.map((email) => <EmailRecord key={email.email_id} email={email} label={email.category === "MEETING" ? "MEETING INVITE" : "TRAVEL UPDATE"} />) : <EmptyState>Completed workflows will leave sample emails here.</EmptyState>}
        </Disclosure>
        <Disclosure title="Inbox" meta={`${inbox.length} seeded messages`}>
          {inbox.length ? inbox.map((email) => (
            <EmailRecord key={email.email_id} email={email} label={`${email.status} · ${email.priority} PRIORITY`} />
          )) : <EmptyState>No inbox messages.</EmptyState>}
        </Disclosure>
      </div>
      <p className="drawer-footnote">Sample workspace messages only; nothing is sent to external inboxes.</p>
    </>
  );
}

function TravelPanel({ workspace, onClose }) {
  const itineraries = [...workspace.travel_itineraries].reverse();
  return (
    <>
      <PanelHeading
        eyebrow="TRAVEL"
        title="Trips & coordination"
        detail="Itinerary drafts, approvals, and the sample email for each traveler."
        onClose={onClose}
      />
      <div className="drawer-list">
        {itineraries.length ? itineraries.map((trip) => {
          const email = workspace.sent_emails.find((item) => item.related_id === trip.itinerary_id);
          const approvals = workspace.travel_visa_requests.filter((item) => item.employee_name === trip.employee_name);
          const contacts = trip.coordination_requests || workspace.travel_coordination.filter((item) => item.employee_name === trip.employee_name);
          return (
            <Disclosure
              key={trip.itinerary_id}
              title={`${trip.employee_name} · ${trip.destination}`}
              meta={`${displayDate(trip.departure_date)} – ${displayDate(trip.return_date)} · ${trip.status.replaceAll("_", " ")}`}
              open
            >
              <p className="drawer-copy">{trip.trip_purpose}</p>
              <div className="record-facts">
                <span>OFFICE</span><strong>{trip.office}</strong>
                <span>LOCAL TIMEZONE</span><strong>{trip.timezone || "Not specified"}</strong>
              </div>
              {(trip.days || []).map((item) => (
                <div className="travel-day" key={item.date}>
                  <strong>{displayDate(item.date)}</strong><span>{item.plan}</span>
                </div>
              ))}
              {contacts.length > 0 && (
                <Disclosure title="Destination contact drafts" meta={`${contacts.length} request${contacts.length === 1 ? "" : "s"}`}>
                  {contacts.map((contact) => (
                    <div className="contact-record" key={contact.request_id}>
                      <strong>{contact.contact_name}</strong>
                      <span>{contact.contact_role} · {contact.contact_email}</span>
                      <small>{contact.status.replaceAll("_", " ")}</small>
                      <p>{contact.message}</p>
                    </div>
                  ))}
                </Disclosure>
              )}
              {approvals.map((approval) => (
                <div className="approval-record" key={approval.request_id}>
                  <span>TRAVEL APPROVAL · {approval.status.replaceAll("_", " ")}</span>
                  <p>{approval.visa_type} · {approval.policy_verdict.replaceAll("_", " ")}</p>
                </div>
              ))}
              {email && <EmailRecord email={email} label="TRAVELER UPDATE" />}
            </Disclosure>
          );
        }) : <EmptyState>Travel plans will appear here after a travel request.</EmptyState>}
      </div>
      <p className="drawer-footnote">Travel and contact outreach are drafts; flights and hotels are not booked.</p>
    </>
  );
}

function BriefingPanel({ workspace, onClose }) {
  const briefings = [...workspace.briefing_history].reverse();
  const briefing = workspace.latest_briefing || briefings[0];
  const currentUser = workspace.directory[workspace.current_user];
  return (
    <>
      <PanelHeading
        eyebrow="DAILY BRIEFING"
        title="Morning briefings"
        detail="Your schedule, messages, open work, and follow-ups."
        onClose={onClose}
      />
      {briefing ? (
        <div className="drawer-list">
          <p className="briefing-date">{displayDate(briefing.briefing_date, { weekday: "long", month: "long", day: "numeric", year: "numeric" })}</p>
          <Disclosure title="Today's schedule" meta={`${briefing.schedule.length} meeting${briefing.schedule.length === 1 ? "" : "s"}`} open>
            {briefing.schedule.length ? briefing.schedule.map((event) => (
              <div className="briefing-row" key={event.event_id}>
                <strong>{event.title}</strong>
                <span>{currentUser ? `${localDate(event.start_time_utc, currentUser.timezone)} · ${localEventTime(event, currentUser)} ${currentUser.timezone} · ` : ""}{attendeesForEvent(event, workspace).map(({ employee, email }) => employee?.name || email).join(", ")}</span>
                <small>{event.duration_minutes} minutes</small>
              </div>
            )) : <EmptyState>No meetings are scheduled.</EmptyState>}
          </Disclosure>
          <Disclosure title="Important email" meta={`${briefing.important_emails.length} item${briefing.important_emails.length === 1 ? "" : "s"}`}>
            {briefing.important_emails.map((email) => <EmailRecord key={email.email_id} email={email} label={`${email.priority} PRIORITY`} />)}
          </Disclosure>
          <Disclosure title="Tasks & follow-ups" meta={`${briefing.action_items.length} action${briefing.action_items.length === 1 ? "" : "s"}`}>
            {briefing.action_items.map((item) => (
              <div className="briefing-row" key={item.id}>
                <strong>{item.description}</strong>
                <span>{item.owner || "Unassigned"} · {displayDate(item.due_date)}</span>
                <small>{item.timeliness.replaceAll("_", " ")}</small>
              </div>
            ))}
          </Disclosure>
        </div>
      ) : <EmptyState>Ask for a morning briefing and the full briefing will be saved here.</EmptyState>}
    </>
  );
}

function PeoplePanel({ workspace, onClose }) {
  const employees = Object.entries(workspace.directory);
  return (
    <>
      <PanelHeading
        eyebrow="PEOPLE"
        title="Employees"
        detail={`${employees.length} people · roles, timezones, and their calendar events.`}
        onClose={onClose}
      />
      <div className="drawer-list">
        {employees.map(([key, employee]) => {
          const meetings = workspace.calendar_events.filter((event) => event.attendees?.includes(employee.email))
            .sort((left, right) => left.start_time_utc.localeCompare(right.start_time_utc));
          return (
            <Disclosure
              key={key}
              title={employee.name}
              meta={`${employee.role} · ${employee.department}`}
            >
              <div className="record-facts">
                <span>EMAIL</span><strong>{employee.email}</strong>
                <span>TIMEZONE</span><strong>{employee.timezone}</strong>
                <span>WORK HOURS</span><strong>{employee.work_hours?.[0]}:00–{employee.work_hours?.[1]}:00 local</strong>
              </div>
              <div className="employee-meetings">
                <div className="employee-section-label">CALENDAR · {meetings.length} EVENTS</div>
                {meetings.length ? meetings.map((event) => (
                  <div className="briefing-row" key={event.event_id}>
                    <strong>{event.title}</strong>
                    <span>{localDate(event.start_time_utc, employee.timezone)} · {localEventTime(event, employee)}</span>
                    <small>{event.status}</small>
                  </div>
                )) : <EmptyState>No meetings recorded.</EmptyState>}
              </div>
            </Disclosure>
          );
        })}
      </div>
    </>
  );
}

function DocumentsPanel({ workspace, onClose }) {
  const shares = [...workspace.shared_documents].reverse();
  return (
    <>
      <PanelHeading
        eyebrow="DOCUMENTS"
        title="Shared materials"
        detail="Retrieved versions and recorded share details."
        onClose={onClose}
      />
      <div className="drawer-list">
        {shares.length ? shares.flatMap((share) => share.documents.map((document) => (
          <Disclosure
            key={`${share.share_id}-${document.document_id}`}
            title={document.title}
            meta={`${document.version} · ${document.updated_at} · shared with ${share.recipient}`}
            open
          >
            <p className="drawer-copy">{document.summary}</p>
            <div className="record-facts">
              <span>SOURCE</span><strong>{document.source}</strong>
              <span>SHARE STATUS</span><strong>{share.status}</strong>
            </div>
            {document.url && <a className="drawer-link" href={document.url} target="_blank" rel="noreferrer">Open document</a>}
          </Disclosure>
        ))) : <EmptyState>Shared document versions will appear here after a retrieval request.</EmptyState>}
      </div>
      <p className="drawer-footnote">Links point to the seeded demo document catalog.</p>
    </>
  );
}

export default function WorkspaceDrawer({ activePanel, workspace = EMPTY_WORKSPACE, onClose }) {
  useEffect(() => {
    if (!activePanel) return undefined;
    function onKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activePanel, onClose]);

  if (!activePanel) return null;

  const commonProps = { workspace, onClose };
  const contents = {
    calendar: <CalendarPanel {...commonProps} />,
    emails: <EmailPanel {...commonProps} />,
    travel: <TravelPanel {...commonProps} />,
    briefing: <BriefingPanel {...commonProps} />,
    people: <PeoplePanel {...commonProps} />,
    documents: <DocumentsPanel {...commonProps} />,
  }[activePanel];

  return (
    <div className="drawer-scrim" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section className="workspace-drawer" role="dialog" aria-modal="true" aria-label="Workspace details">
        <div className="drawer-panel-content">
          {contents && <div className="drawer-panel-heading">
            {contents}
          </div>}
        </div>
      </section>
    </div>
  );
}

export function WorkspaceMenu({ open, activePanel, workspace = EMPTY_WORKSPACE, onToggle, onSelect }) {
  const menuRef = useRef(null);
  const active = PANELS.find((panel) => panel.id === activePanel);

  useEffect(() => {
    if (!open) return undefined;
    function dismiss(event) {
      if (event.key === "Escape" || !menuRef.current?.contains(event.target)) onToggle();
    }
    window.addEventListener("keydown", dismiss);
    window.addEventListener("pointerdown", dismiss);
    return () => {
      window.removeEventListener("keydown", dismiss);
      window.removeEventListener("pointerdown", dismiss);
    };
  }, [open, onToggle]);

  return (
    <div className="workspace-menu-wrap" ref={menuRef}>
      <button className={`workspace-menu-trigger ${open ? "menu-open" : ""}`} onClick={onToggle} aria-expanded={open} aria-haspopup="menu">
        <span className="menu-trigger-mark"><span /><span /><span /></span>
        <span>{active?.label || "Workspace"}</span>
        <ChevronDown size={14} className={open ? "menu-chevron-open" : ""} />
      </button>
      {open && (
        <nav className="workspace-menu" aria-label="Workspace views" role="menu">
          {PANELS.map(({ id, label, icon: Icon, count }) => (
            <button
              key={id}
              className={`workspace-menu-item ${activePanel === id ? "workspace-menu-item-active" : ""}`}
              onClick={() => onSelect(id)}
              role="menuitem"
            >
              <Icon size={15} strokeWidth={1.6} />
              <span>{label}</span>
              <small>{count(workspace)}</small>
            </button>
          ))}
        </nav>
      )}
    </div>
  );
}
