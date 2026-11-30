import { useCallback, useEffect, useRef, useState } from "react";
import { Room, RoomEvent, Track } from "livekit-client";
import { Mic, MicOff } from "lucide-react";
import WorkspaceDrawer, { WorkspaceMenu } from "./WorkspaceDrawer.jsx";

let sessionInitialization;

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: { "Content-Type": "application/json", ...options.headers },
    });
  } catch {
    throw new Error("I can't reach the AdminHelp server. Check that the backend is running.");
  }
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : "";
    throw new Error(detail || `The request could not be completed (status ${response.status}).`);
  }
  return payload;
}

function getOrCreateSessionId() {
  if (!sessionInitialization) {
    sessionInitialization = (async () => {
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
      return id;
    })().catch((requestError) => {
      sessionInitialization = null;
      throw requestError;
    });
  }
  return sessionInitialization;
}

function watchAudio(track, onLevel) {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass || !track.mediaStreamTrack) return () => {};

  const context = new AudioContextClass();
  const source = context.createMediaStreamSource(new MediaStream([track.mediaStreamTrack]));
  const analyser = context.createAnalyser();
  analyser.fftSize = 256;
  source.connect(analyser);
  const samples = new Uint8Array(analyser.fftSize);
  let frame = 0;
  let active = true;

  const measure = () => {
    if (!active) return;
    analyser.getByteTimeDomainData(samples);
    let power = 0;
    for (const sample of samples) {
      const amplitude = (sample - 128) / 128;
      power += amplitude * amplitude;
    }
    onLevel(Math.min(1, Math.sqrt(power / samples.length) * 4));
    frame = requestAnimationFrame(measure);
  };
  measure();

  return () => {
    active = false;
    cancelAnimationFrame(frame);
    source.disconnect();
    void context.close();
  };
}

function App() {
  const [sessionId, setSessionId] = useState("");
  const [workspace, setWorkspace] = useState(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [activePanel, setActivePanel] = useState("");
  const [connection, setConnection] = useState("disconnected");
  const [agentReady, setAgentReady] = useState(false);
  const [microphoneMuted, setMicrophoneMuted] = useState(false);
  const [agentState, setAgentState] = useState("disconnected");
  const [caption, setCaption] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [audioLevel, setAudioLevel] = useState(0);
  const [text, setText] = useState("");
  const [scenarios, setScenarios] = useState([]);
  const [workflowRunning, setWorkflowRunning] = useState(false);
  const [keyboardActive, setKeyboardActive] = useState(false);
  const [error, setError] = useState("");
  const roomRef = useRef(null);
  const inputRef = useRef(null);
  const audioMetersRef = useRef(new Map());
  const dismissTimerRef = useRef(null);
  const keyboardTimerRef = useRef(null);
  const agentTimerRef = useRef(null);

  const refreshSession = useCallback(async (id) => {
    const data = await api(`/api/session/${id}/state`);
    setSessionId(id);
    setWorkspace(data);
    return data;
  }, []);

  const toggleMenu = useCallback(() => setMenuOpen((open) => !open), []);
  const closePanel = useCallback(() => setActivePanel(""), []);

  function showPanel(panel) {
    setActivePanel(panel);
    setMenuOpen(false);
  }

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const id = await getOrCreateSessionId();
        await refreshSession(id);
        const scenarioData = await api("/api/scenarios");
        if (active) setScenarios(scenarioData);
      } catch (requestError) {
        if (active) setError(requestError.message);
      }
    }
    initialize();
    return () => {
      active = false;
    };
  }, [refreshSession]);

  const stopMeters = useCallback(() => {
    for (const stop of audioMetersRef.current.values()) stop();
    audioMetersRef.current.clear();
    setAudioLevel(0);
  }, []);

  const disconnect = useCallback(() => {
    stopMeters();
    roomRef.current?.disconnect();
    roomRef.current = null;
    setAgentReady(false);
    setMicrophoneMuted(false);
    setConnection("disconnected");
    setAgentState("disconnected");
    window.clearTimeout(agentTimerRef.current);
  }, [stopMeters]);

  useEffect(() => () => {
    disconnect();
    window.clearTimeout(dismissTimerRef.current);
    window.clearTimeout(keyboardTimerRef.current);
    window.clearTimeout(agentTimerRef.current);
  }, [disconnect]);

  async function connect() {
    if (!sessionId || roomRef.current) return;
    setError("");
    setConnection("connecting");
    setAgentState("connecting");
    const room = new Room({ adaptiveStream: true, dynacast: true });
    roomRef.current = room;

    room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
      if (topic === "agent_telemetry" || topic === "voice_captions" || topic === "agent_state") {
        try {
          const packet = JSON.parse(new TextDecoder().decode(payload));
          if (topic === "agent_telemetry") {
            setTelemetry(packet);
            window.clearTimeout(dismissTimerRef.current);
            if (packet.status === "completed" || packet.status === "error") {
              void refreshSession(sessionId).catch((requestError) => {
                setError(`Workspace records could not be refreshed. ${requestError.message}`);
              });
            }
            if (packet.status === "completed" || packet.status === "error") {
              dismissTimerRef.current = window.setTimeout(() => setTelemetry(null), 4000);
            }
          } else if (topic === "agent_state") {
            setAgentState(packet.state);
          } else if (topic === "voice_captions" && packet.text) {
            setCaption({ speaker: packet.speaker, text: packet.text, key: Date.now() });
            if (packet.speaker === "assistant") {
              void refreshSession(sessionId).catch((requestError) => {
                setError(`Workspace records could not be refreshed. ${requestError.message}`);
              });
            }
          }
        } catch (parseError) {
          console.error("Could not read LiveKit room data.", parseError);
          setError("A live session update could not be read.");
        }
      }
    });

    room.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
      if (track.kind !== Track.Kind.Audio) return;
      const element = track.attach();
      element.autoplay = true;
      element.style.display = "none";
      document.body.appendChild(element);
      const meterKey = `${participant.identity}:${track.sid}`;
      audioMetersRef.current.set(meterKey, watchAudio(track, (level) => {
        setAudioLevel(level);
        if (participant.isAgent && level > 0.035) setAgentState("speaking");
      }));
    });

    room.on(RoomEvent.ParticipantConnected, (participant) => {
      if (participant.isAgent) {
        setAgentReady(true);
        setAgentState("listening");
        setError("");
        window.clearTimeout(agentTimerRef.current);
      }
    });

    room.on(RoomEvent.ParticipantDisconnected, (participant) => {
      if (participant.isAgent) {
        setAgentReady(false);
        setMicrophoneMuted(false);
        setAgentState("connecting");
        setError("The voice agent disconnected. Restart the voice worker to continue.");
      }
    });

    room.on(RoomEvent.TrackUnsubscribed, (track, _publication, participant) => {
      track.detach().forEach((element) => element.remove());
      const meterKey = `${participant.identity}:${track.sid}`;
      audioMetersRef.current.get(meterKey)?.();
      audioMetersRef.current.delete(meterKey);
    });

    room.on(RoomEvent.Disconnected, () => {
      stopMeters();
      roomRef.current = null;
      setConnection("disconnected");
      setAgentReady(false);
      setAgentState("disconnected");
    });

    try {
      const credentials = await api(`/api/session/${sessionId}/voice-token`, { method: "POST" });
      await room.connect(credentials.url, credentials.token);
      let microphoneError = "";
      try {
        await room.localParticipant.setMicrophoneEnabled(true);
        const localTrack = room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track;
        if (localTrack) {
          audioMetersRef.current.set("microphone", watchAudio(localTrack, setAudioLevel));
        }
      } catch (microphoneRequestError) {
        microphoneError = `Microphone unavailable. The voice session is connected, but typed commands are still available. ${microphoneRequestError.message}`;
      }
      const connectedAgent = [...room.remoteParticipants.values()].some((participant) => participant.isAgent);
      setAgentReady(connectedAgent);
      setMicrophoneMuted(Boolean(microphoneError));
      setConnection("connected");
      setAgentState(connectedAgent ? "listening" : "connecting");
      if (microphoneError) setError(microphoneError);
      if (!connectedAgent) {
        agentTimerRef.current = window.setTimeout(() => {
          if (!roomRef.current || roomRef.current !== room) return;
          setError("The voice agent is not online. Start it with `python voice_agent.py dev`.");
        }, 12000);
      }
    } catch (requestError) {
      room.disconnect();
      roomRef.current = null;
      setConnection("disconnected");
      setAgentReady(false);
      setMicrophoneMuted(false);
      setAgentState("disconnected");
      setError(requestError.message);
    }
  }

  async function sendText(event) {
    event.preventDefault();
    const message = text.trim();
    const room = roomRef.current;
    if (!message || !sessionId || workflowRunning) return;
    setError("");
    setCaption({ speaker: "user", text: message, key: Date.now() });
    setText("");

    if (room && connection === "connected" && agentReady) {
      try {
        await room.localParticipant.publishData(
          new TextEncoder().encode(JSON.stringify({ text: message })),
          { reliable: true, topic: "voice_text" },
        );
      } catch (requestError) {
        setText(message);
        setError(`Your message could not be sent. ${requestError.message}`);
      }
      return;
    }

    setWorkflowRunning(true);
    try {
      const result = await api(`/api/session/${sessionId}/run`, {
        method: "POST",
        body: JSON.stringify({
          prompt: message,
          model_id: "gemini-3.1-flash-lite",
          ...(room && connection === "connected" ? { room_name: room.name } : {}),
        }),
      });
      if (result.summary) {
        setCaption({ speaker: "assistant", text: result.summary, key: Date.now() });
      }
      await refreshSession(sessionId);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setWorkflowRunning(false);
    }
  }

  async function toggleMicrophone() {
    const room = roomRef.current;
    if (!room || connection !== "connected" || !agentReady) return;
    const nextEnabled = microphoneMuted;
    try {
      await room.localParticipant.setMicrophoneEnabled(nextEnabled);
      setMicrophoneMuted(!nextEnabled);
      setError("");
    } catch (requestError) {
      setError(`The microphone could not be ${nextEnabled ? "unmuted" : "muted"}. ${requestError.message}`);
    }
  }

  function chooseSuggestion(scenario) {
    setText(scenario.prompt);
    inputRef.current?.focus();
    setKeyboardActive(true);
  }

  function onGlobalKeyDown(event) {
    if (
      event.key.length !== 1
      || event.ctrlKey
      || event.metaKey
      || event.altKey
      || event.target === inputRef.current
    ) return;
    setKeyboardActive(true);
    inputRef.current?.focus();
    window.clearTimeout(keyboardTimerRef.current);
    keyboardTimerRef.current = window.setTimeout(() => setKeyboardActive(false), 1800);
  }

  useEffect(() => {
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  });

  const active = workflowRunning ? "thinking" : connection === "connected" ? agentState : connection;
  const telemetryStatus = telemetry?.status === "running" ? "⟳" : telemetry?.status === "error" ? "!" : "✓";
  const amplitude = Math.max(audioLevel, active === "thinking" ? 0.2 : 0.06);

  return (
    <main className={`ambient-canvas state-${active} ${telemetry ? "has-telemetry" : ""}`} style={{ "--energy": amplitude }}>
      <header className="ambient-header">
        <div className="wordmark"><span className="wordmark-orbit" /> ADMINHELP</div>
        <div className="header-controls">
          <WorkspaceMenu
            open={menuOpen}
            activePanel={activePanel}
            workspace={workspace || undefined}
            onToggle={toggleMenu}
            onSelect={showPanel}
          />
          <div className="connection-indicator">
            <span className={`connection-dot ${connection}`} />
            {connection === "connected"
              ? agentReady ? "VOICE AGENT ONLINE" : "WAITING FOR AGENT"
              : connection.toUpperCase()}
          </div>
        </div>
      </header>

      <section className="voice-stage" aria-label="Voice assistant">
        <div className="core-wrap">
          <div className="core-orbit orbit-outer" />
          <div className="core-orbit orbit-middle" />
          <div className="core-orbit orbit-inner" />
          <div className="voice-core"><span className="core-light" /></div>
          <div className="core-state">{active.replaceAll("_", " ")}</div>
        </div>

        <div className="caption-area" aria-live="polite">
          {caption ? (
            <p key={caption.key} className={`cinematic-caption speaker-${caption.speaker}`}>
              {caption.text}
            </p>
          ) : (
            <p className="caption-prompt">
              {connection === "connected" && agentReady
                ? "I'm listening. What would you like to take care of?"
                : connection === "connected"
                  ? "Connecting to your voice assistant…"
                  : "A quieter way to get things done."}
            </p>
          )}
        </div>
      </section>

      {telemetry && (
        <div key={`${telemetry.agent}-${telemetry.status}-${telemetry.summary}`} className={`telemetry-pill telemetry-${telemetry.status}`}>
          <span className="telemetry-icon">{telemetryStatus}</span>
          <span>{telemetry.agent}</span>
          <span className="telemetry-separator">::</span>
          <span className="telemetry-summary">{telemetry.summary}</span>
        </div>
      )}

      <div className="input-dock">
        <div className="prompt-suggestions" aria-label="Suggested workflows">
          {scenarios.map((scenario) => (
            <button
              key={scenario.name}
              className="prompt-suggestion"
              onClick={() => chooseSuggestion(scenario)}
              disabled={!sessionId || workflowRunning}
              title={scenario.prompt}
            >
              {scenario.name}
            </button>
          ))}
        </div>
        <form className={`ghost-input ${keyboardActive ? "keyboard-active" : ""}`} onSubmit={sendText}>
          <input
            ref={inputRef}
            aria-label="Send a message"
            placeholder={workflowRunning ? "Working on your request…" : "Ask anything, or choose a workflow…"}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setKeyboardActive(Boolean(event.target.value));
            }}
            onFocus={() => setKeyboardActive(true)}
            onBlur={() => setKeyboardActive(false)}
            disabled={!sessionId || workflowRunning}
          />
          <button type="submit" aria-label="Send message" disabled={!text.trim() || !sessionId || workflowRunning}>
            <span aria-hidden="true">{workflowRunning ? "…" : "↑"}</span>
          </button>
        </form>
        <div className="voice-controls">
          <button
            className={`microphone-toggle ${microphoneMuted ? "microphone-muted" : ""}`}
            onClick={toggleMicrophone}
            disabled={connection !== "connected" || !agentReady}
            aria-label={microphoneMuted ? "Unmute microphone" : "Mute microphone"}
            aria-pressed={microphoneMuted}
            title={connection === "connected" ? microphoneMuted ? "Unmute microphone" : "Mute microphone" : "Microphone is available in a voice session"}
          >
            {microphoneMuted ? <MicOff size={15} /> : <Mic size={15} />}
            <span>{connection !== "connected" ? "VOICE MIC" : microphoneMuted ? "MUTED" : "MIC ON"}</span>
          </button>
          <button
            className={`voice-toggle ${connection === "connected" ? "voice-toggle-active" : ""}`}
            onClick={connection === "connected" ? disconnect : connect}
            disabled={!sessionId || connection === "connecting"}
          >
            <span className="toggle-glyph" aria-hidden="true">{connection === "connected" ? "Ⅱ" : "↗"}</span>
            {connection === "connected" ? "END SESSION" : connection === "connecting" ? "CONNECTING" : "START VOICE"}
          </button>
        </div>
      </div>

      {error && <div className="ambient-error" role="alert">{error}</div>}
      <WorkspaceDrawer
        activePanel={activePanel}
        workspace={workspace || undefined}
        onClose={closePanel}
      />
    </main>
  );
}

export default App;
