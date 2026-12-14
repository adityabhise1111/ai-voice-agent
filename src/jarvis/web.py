from __future__ import annotations

import asyncio
import json
import threading
import time
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from jarvis.app import JarvisApp, load_config
from jarvis.contracts import (
    AuditEvent,
    CancellationToken,
    ErrorCode,
    JarvisError,
    OwnerChannel,
    OwnerReply,
    UserRequest,
    new_id,
)
from jarvis.safety import RuntimeCancellationToken
from jarvis.voice import (
    EnergyRecorder,
    FasterWhisperSTT,
    SoundDeviceAudioInput,
    WinsoundEarcon,
)

_HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Jarvis — AI Voice Assistant</title>
  <style>
    :root {
      --bg: #0b1120; --panel: #111827; --card: #1e293b; --border: #334155;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --green: #10b981;
      --red: #ef4444; --amber: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column;
    }
    header {
      display: flex; align-items: center; justify-content: space-between;
      padding: 12px 18px; background: var(--panel); border-bottom: 1px solid var(--border);
    }
    .brand { display: flex; align-items: center; gap: 12px; font-weight: 700; font-size: 18px; }
    .pill {
      font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 999px;
      background: #1e3a8a; color: #93c5fd;
    }
    .controls { display: flex; align-items: center; gap: 12px; font-size: 13px; }
    .controls label { display: flex; align-items: center; gap: 6px; cursor: pointer; color: var(--muted); }
    button {
      border: 0; border-radius: 8px; padding: 8px 14px; font-weight: 600; cursor: pointer;
      font-size: 14px; color: #fff; transition: opacity .15s;
    }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-stop { background: #991b1b; }
    .btn-speak { background: #2563eb; }
    .btn-speak.listening { background: #dc2626; }
    .btn-send { background: var(--green); color: #042f2e; }
    .btn-approve { background: #059669; }
    .btn-deny { background: #dc2626; }
    .btn-edit { background: #475569; }
    main {
      flex: 1; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 12px;
      max-width: 900px; width: 100%; margin: 0 auto;
    }
    .msg {
      padding: 12px 14px; border-radius: 12px; line-height: 1.5; white-space: pre-wrap; max-width: 85%;
    }
    .msg.You { align-self: flex-end; background: #0c4a6e; border: 1px solid #0284c7; }
    .msg.Jarvis { align-self: flex-start; background: var(--card); border: 1px solid var(--border); }
    .msg.System {
      align-self: center; background: transparent; color: var(--amber); font-size: 13px;
      border: 1px dashed #475569;
    }
    .sender {
      font-size: 11px; font-weight: 700; text-transform: uppercase; opacity: 0.75; margin-bottom: 4px;
    }
    .meta {
      margin-top: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
      font-size: 12px; color: var(--muted);
    }
    .link-pill {
      display: inline-block; padding: 4px 10px; border-radius: 999px;
      background: #0ea5e9; color: #082f49; font-weight: 700; text-decoration: none;
    }
    .link-pill:hover { opacity: 0.9; }
    .time-badge {
      padding: 2px 8px; border-radius: 999px; background: #0f172a; border: 1px solid var(--border);
    }
    #thinkingBar {
      display: none; padding: 6px 18px; background: #0f172a; border-top: 1px solid var(--border);
      font-size: 12px; color: #93c5fd; font-family: ui-monospace, Consolas, monospace;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    #thinkingBar.show { display: block; }
    #approvalBar {
      display: none; align-items: center; gap: 10px; padding: 10px 18px;
      background: #1e293b; border-top: 1px solid var(--amber);
    }
    #approvalBar.show { display: flex; }
    footer {
      display: flex; gap: 10px; padding: 12px 18px; background: var(--panel);
      border-top: 1px solid var(--border);
    }
    input[type="text"] {
      flex: 1; background: #0f172a; color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 10px 12px; font-size: 15px; outline: none;
    }
    input[type="text"]:focus { border-color: var(--accent); }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>JARVIS</span>
      <span id="statusPill" class="pill">Ready</span>
    </div>
    <div class="controls">
      <label><input type="checkbox" id="ttsToggle" checked /> Voice Output</label>
      <button class="btn-stop" id="stopBtn">Stop</button>
    </div>
  </header>

  <main id="chat"></main>

  <div id="thinkingBar"></div>

  <div id="approvalBar">
    <span style="color:#fde68a;font-weight:600;font-size:13px;">Approval required:</span>
    <button class="btn-approve" onclick="sendApproval('yes')">Approve (Yes)</button>
    <button class="btn-deny" onclick="sendApproval('no')">Deny (No)</button>
    <button class="btn-edit" onclick="sendApproval('change')">Edit</button>
  </div>

  <footer>
    <button class="btn-speak" id="speakBtn">Speak</button>
    <input type="text" id="textInput" placeholder="Ask Jarvis anything (WhatsApp, browser search, etc.)..." />
    <button class="btn-send" id="sendBtn">Send</button>
  </footer>

  <script>
    const chatEl = document.getElementById("chat");
    const statusEl = document.getElementById("statusPill");
    const thinkingBar = document.getElementById("thinkingBar");
    const approvalBar = document.getElementById("approvalBar");
    const textInput = document.getElementById("textInput");
    const sendBtn = document.getElementById("sendBtn");
    const speakBtn = document.getElementById("speakBtn");
    const stopBtn = document.getElementById("stopBtn");
    const ttsToggle = document.getElementById("ttsToggle");

    const tabId = (window.crypto && crypto.randomUUID)
      ? window.crypto.randomUUID()
      : (String(Date.now()) + "-" + Math.random().toString(36).slice(2));
    let lastMsgId = 0;
    let awaitingApproval = false;
    let localVoiceReady = false;

    function speakText(text) {
      if (!ttsToggle.checked || !("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.rate = 1.05;
      window.speechSynthesis.speak(u);
    }

    function appendMsg(m) {
      const speaker = m.speaker;
      const text = m.text;
      const div = document.createElement("div");
      div.className = "msg " + speaker;
      const s = document.createElement("div");
      s.className = "sender";
      s.textContent = speaker;
      const b = document.createElement("div");
      b.textContent = text;
      div.appendChild(s);
      div.appendChild(b);
      if ((m.links && m.links.length) || m.elapsed_s !== undefined && m.elapsed_s !== null) {
        const meta = document.createElement("div");
        meta.className = "meta";
        if (m.links && m.links.length) {
          const prefix = document.createElement("span");
          prefix.textContent = "Task done — see it here:";
          meta.appendChild(prefix);
          for (const lk of m.links) {
            const a = document.createElement("a");
            a.className = "link-pill";
            a.href = lk.url;
            a.target = "_blank";
            a.rel = "noopener noreferrer";
            a.textContent = lk.label;
            meta.appendChild(a);
          }
        }
        if (m.elapsed_s !== undefined && m.elapsed_s !== null) {
          const tb = document.createElement("span");
          tb.className = "time-badge";
          tb.textContent = "Took " + m.elapsed_s + "s";
          meta.appendChild(tb);
        }
        div.appendChild(meta);
      }
      chatEl.appendChild(div);
      chatEl.scrollTop = chatEl.scrollHeight;
    }

    async function pollState() {
      try {
        const res = await fetch(
          "/api/state?session=" + encodeURIComponent(tabId) + "&since=" + lastMsgId
        );
        const data = await res.json();
        statusEl.textContent = data.status;
        awaitingApproval = data.awaiting_approval;
        localVoiceReady = Boolean(data.local_voice);
        approvalBar.classList.toggle("show", awaitingApproval);
        if (data.thinking_line) {
          thinkingBar.textContent = "▸ " + data.thinking_line;
          thinkingBar.classList.add("show");
        } else {
          thinkingBar.classList.remove("show");
        }
        for (const m of data.messages) {
          lastMsgId = Math.max(lastMsgId, m.id);
          appendMsg(m);
          if (m.speaker === "Jarvis") speakText(m.text);
        }
      } catch (e) {}
    }
    setInterval(pollState, 350);
    pollState();

    async function sendText(text) {
      const clean = text.trim();
      if (!clean) return;
      if (awaitingApproval) {
        await sendApproval(clean);
        return;
      }
      await fetch("/api/chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({session: tabId, text: clean})
      });
    }

    async function sendApproval(decision) {
      await fetch("/api/approve", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({session: tabId, text: decision})
      });
    }

    sendBtn.onclick = () => { sendText(textInput.value); textInput.value = ""; };
    textInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { sendText(textInput.value); textInput.value = ""; }
    });
    stopBtn.onclick = async () => {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      await fetch("/api/stop", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({session: tabId})
      });
    };

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    let browserRec = null;
    if (SpeechRec) {
      browserRec = new SpeechRec();
      browserRec.lang = "en-US";
      browserRec.interimResults = false;
      browserRec.onstart = () => {
        speakBtn.classList.add("listening"); speakBtn.textContent = "Listening...";
      };
      browserRec.onend = () => { speakBtn.classList.remove("listening"); speakBtn.textContent = "Speak"; };
      browserRec.onresult = (e) => {
        const transcript = e.results[0][0].transcript;
        if (transcript) sendText(transcript);
      };
      browserRec.onerror = (e) => {
        appendMsg({
          speaker: "System",
          text: "Browser voice error (" + e.error + "). Using local mic if available."
        });
      };
    }

    speakBtn.onclick = async () => {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      if (localVoiceReady) {
        speakBtn.classList.add("listening");
        speakBtn.textContent = "Listening...";
        try {
          await fetch("/api/voice", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({session: tabId})
          });
        } finally {
          speakBtn.classList.remove("listening");
          speakBtn.textContent = "Speak";
        }
        return;
      }
      if (browserRec) {
        browserRec.start();
      } else {
        appendMsg({speaker: "System", text: "Voice input is still loading or unavailable in this browser."});
      }
    };
  </script>
</body>
</html>
"""


class _WebOwnerChannel(OwnerChannel):
    """OwnerChannel bridging JarvisApp prompts/approvals to the web UI state."""

    def __init__(self, server: JarvisWebServer) -> None:
        self._server = server

    async def say(self, text: str, *, token: CancellationToken) -> None:
        token.raise_if_cancelled()
        self._server.add_message("Jarvis", text)

    async def listen_short(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        token.raise_if_cancelled()
        return await self._server.await_approval(max_seconds=max_seconds, token=token)

    async def read_line(self, prompt: str, timeout_s: float) -> str | None:
        self._server.add_message("Jarvis", prompt)
        try:
            reply = await self._server.await_approval(
                max_seconds=timeout_s, token=RuntimeCancellationToken()
            )
            return reply.text
        except JarvisError:
            return None


class JarvisWebServer:
    """Thread-safe local web UI server for Jarvis."""

    def __init__(self, config_path: Path, *, host: str = "127.0.0.1", port: int = 8000) -> None:
        self._config_path = config_path
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._active_session = "default"
        self._status = "Starting..."
        self._awaiting_approval = False
        self._reply_future: asyncio.Future[OwnerReply] | None = None
        self._active_token: CancellationToken | None = None
        self._busy = False
        self._loop = asyncio.new_event_loop()
        self._app: JarvisApp | None = None
        self._audio: SoundDeviceAudioInput | None = None
        self._recorder: EnergyRecorder | None = None
        self._stt: FasterWhisperSTT | None = None
        self._earcon: WinsoundEarcon | None = None
        self._local_voice_ready = False
        self._thinking_line = ""
        self._used_whatsapp = False
        self._used_browser = False

    def _get_or_create_session(self, session_id: str) -> dict[str, Any]:
        sid = session_id or "default"
        sess = self._sessions.get(sid)
        if sess is None:
            sess = {"messages": [], "next_id": 1, "last_summary": None}
            self._sessions[sid] = sess
        return sess

    def add_message(
        self,
        speaker: str,
        text: str,
        *,
        session_id: str | None = None,
        links: list[dict[str, str]] | None = None,
        elapsed_s: float | None = None,
    ) -> None:
        with self._lock:
            sess = self._get_or_create_session(session_id or self._active_session)
            msg: dict[str, Any] = {"id": sess["next_id"], "speaker": speaker, "text": text}
            if links:
                msg["links"] = links
            if elapsed_s is not None:
                msg["elapsed_s"] = elapsed_s
            sess["messages"].append(msg)
            sess["next_id"] += 1

    def set_status(self, status: str) -> None:
        with self._lock:
            self._status = status

    def set_thinking(self, line: str) -> None:
        with self._lock:
            self._thinking_line = line

    def get_state(self, since: int, session_id: str = "default") -> dict[str, Any]:
        with self._lock:
            sess = self._get_or_create_session(session_id)
            msgs = [m for m in sess["messages"] if m["id"] > since]
            is_active = (session_id == self._active_session) or (not self._busy)
            return {
                "status": self._status if is_active else "Busy...",
                "awaiting_approval": self._awaiting_approval if session_id == self._active_session else False,
                "local_voice": self._local_voice_ready,
                "thinking_line": self._thinking_line if session_id == self._active_session else "",
                "messages": msgs,
            }

    async def await_approval(self, *, max_seconds: float, token: CancellationToken) -> OwnerReply:
        with self._lock:
            self._awaiting_approval = True
            self._status = "Awaiting approval..."
        fut: asyncio.Future[OwnerReply] = self._loop.create_future()
        self._reply_future = fut
        try:
            return await asyncio.wait_for(fut, timeout=max_seconds)
        except TimeoutError as exc:
            raise JarvisError(ErrorCode.TIMEOUT, "Approval timed out") from exc
        finally:
            self._reply_future = None
            with self._lock:
                self._awaiting_approval = False

    def submit_voice(self, session_id: str = "default") -> None:
        if not self._local_voice_ready or self._recorder is None or self._stt is None:
            self.add_message(
                "System",
                "Local voice STT is still loading or unavailable.",
                session_id=session_id,
            )
            return
        if self._busy and not self._awaiting_approval:
            self.add_message(
                "System",
                "Jarvis is still working on the previous request...",
                session_id=session_id,
            )
            return
        asyncio.run_coroutine_threadsafe(self._run_voice(session_id), self._loop)

    def _on_audit_event(self, event: AuditEvent) -> None:
        kind = event.kind
        data = event.data
        if kind == "llm_request":
            mc = int(data.get("message_count") or 0)
            self.set_thinking("Planning next step..." if mc > 3 else "Thinking...")
        elif kind == "tool_call":
            tool = str(data.get("tool") or "")
            args = data.get("args") or {}
            if tool.startswith("whatsapp_"):
                self._used_whatsapp = True
            elif tool.startswith("browser_"):
                self._used_browser = True
            if tool == "browser_search":
                eng = args.get("engine", "google")
                self.set_thinking(f"Searching {eng} for {args.get('query', '')!r}...")
            elif tool == "browser_open":
                self.set_thinking(f"Opening {str(args.get('url', ''))[:65]}...")
            elif tool == "browser_snapshot":
                self.set_thinking("Reading current page...")
            elif tool == "browser_click":
                target = args.get("name") or args.get("ref") or "element"
                self.set_thinking(f"Clicking {target!r}...")
            elif tool == "browser_fill":
                self.set_thinking(f"Typing into {args.get('name', 'field')!r}...")
            elif tool == "whatsapp_prepare_message":
                self.set_thinking(f"Finding WhatsApp contact {args.get('contact_query', '')!r}...")
            elif tool == "whatsapp_send_prepared":
                self.set_thinking("Preparing to send WhatsApp message...")
            elif tool == "whatsapp_cancel_prepared":
                self.set_thinking("Cancelling prepared WhatsApp message...")
            else:
                self.set_thinking(f"Running {tool}...")
        elif kind == "approval_request":
            self.set_thinking("Waiting for your approval...")
        elif kind == "error":
            self.set_thinking(f"Recovering from {data.get('code', 'error')}...")

    async def _collect_links(self, user_text: str, reply: str) -> list[dict[str, str]]:
        links: list[dict[str, str]] = []
        if self._used_whatsapp:
            links.append({"label": "Open WhatsApp", "url": "https://web.whatsapp.com/"})
        if self._used_browser and self._app is not None:
            try:
                if await self._app.browser_adapter.is_connected():
                    cur_url = await self._app.browser_adapter.current_url()
                    if cur_url:
                        links.append({"label": "See it here", "url": cur_url})
                        low_req = user_text.lower()
                        low_rep = reply.lower()
                        if "amazon." in cur_url and ("cart" in low_req or "cart" in low_rep):
                            links.append(
                                {
                                    "label": "Open Amazon Cart",
                                    "url": "https://www.amazon.in/gp/cart/view.html",
                                }
                            )
                        elif "flipkart." in cur_url and ("cart" in low_req or "cart" in low_rep):
                            links.append(
                                {
                                    "label": "Open Flipkart Cart",
                                    "url": "https://www.flipkart.com/viewcart",
                                }
                            )
            except Exception:
                pass
        return links

    async def _run_voice(self, session_id: str = "default") -> None:
        assert self._app is not None and self._recorder is not None and self._stt is not None
        tok = RuntimeCancellationToken()
        if not self._awaiting_approval:
            self._busy = True
            self._active_session = session_id
            self._active_token = tok
            self._used_whatsapp = False
            self._used_browser = False
        t0 = time.perf_counter()
        try:
            if self._audio is not None:
                self._audio.mute()
                self._audio.unmute()
            if self._earcon is not None:
                self._earcon.play("listening")
            self.set_status("Listening...")
            self.set_thinking("Listening to microphone...")
            rec = await self._recorder.record_utterance(
                max_seconds=self._app.config.voice.max_utterance_seconds,
                silence_end_ms=self._app.config.voice.silence_end_ms,
                token=tok,
            )
            self.set_status("Transcribing...")
            self.set_thinking("Transcribing speech...")
            stt_res = await self._stt.transcribe(rec, hints=self._app._stt_hints())
            text = stt_res.text.strip()
            if not text:
                self.add_message("System", "Didn't catch that. Try speaking again.")
                return
            if self._awaiting_approval and self._reply_future is not None and not self._reply_future.done():
                self.add_message("You", text)
                self._reply_future.set_result(OwnerReply(text=text, via="voice", transcript=stt_res))
                return
            self.add_message("You", f"(voice) {text}", session_id=session_id)
            self.set_status("Thinking...")
            t_req = time.perf_counter()
            sess = self._get_or_create_session(session_id)
            self._app.orchestrator.last_task_summary = sess["last_summary"]
            req = UserRequest(
                task_id=new_id(),
                text=text,
                source="voice",
                received_at=datetime.now(UTC),
            )
            reply = await self._app.handle_request(req, tok)
            sess["last_summary"] = self._app.orchestrator.last_task_summary
            elapsed_s = round(time.perf_counter() - t_req, 1)
            links = await self._collect_links(text, reply)
            self.add_message("Jarvis", reply, session_id=session_id, links=links, elapsed_s=elapsed_s)
        except JarvisError as exc:
            if exc.code != ErrorCode.CANCELLED:
                self.add_message(
                    "System",
                    str(exc),
                    session_id=session_id,
                    elapsed_s=round(time.perf_counter() - t0, 1),
                )
        finally:
            if not self._awaiting_approval:
                self._active_token = None
                self._busy = False
                self.set_thinking("")
                self.set_status("Ready")

    def submit_chat(self, text: str, session_id: str = "default") -> None:
        if self._busy or self._app is None:
            self.add_message(
                "System",
                "Jarvis is still working on the previous request...",
                session_id=session_id,
            )
            return
        self.add_message("You", text, session_id=session_id)
        asyncio.run_coroutine_threadsafe(self._run_chat(text, session_id), self._loop)

    def submit_approval(self, text: str, session_id: str = "default") -> None:
        if self._reply_future is not None and not self._reply_future.done():
            self.add_message("You", text, session_id=session_id)
            reply = OwnerReply(text=text, via="console", transcript=None)
            self._loop.call_soon_threadsafe(self._reply_future.set_result, reply)

    def stop_active(self) -> None:
        if self._active_token is not None:
            self._active_token.cancel("user_stop")
        if self._reply_future is not None and not self._reply_future.done():
            self._loop.call_soon_threadsafe(
                self._reply_future.set_exception,
                JarvisError(ErrorCode.CANCELLED, "Cancelled by user"),
            )
        self.set_status("Stopped")

    async def _run_chat(self, text: str, session_id: str = "default") -> None:
        assert self._app is not None
        self._busy = True
        self._active_session = session_id
        self._used_whatsapp = False
        self._used_browser = False
        tok = RuntimeCancellationToken()
        self._active_token = tok
        self.set_status("Thinking...")
        self.set_thinking("Thinking...")
        t0 = time.perf_counter()
        try:
            sess = self._get_or_create_session(session_id)
            self._app.orchestrator.last_task_summary = sess["last_summary"]
            req = UserRequest(
                task_id=new_id(),
                text=text,
                source="console",
                received_at=datetime.now(UTC),
            )
            reply = await self._app.handle_request(req, tok)
            sess["last_summary"] = self._app.orchestrator.last_task_summary
            elapsed_s = round(time.perf_counter() - t0, 1)
            links = await self._collect_links(text, reply)
            self.add_message("Jarvis", reply, session_id=session_id, links=links, elapsed_s=elapsed_s)
        finally:
            self._active_token = None
            self._busy = False
            self.set_thinking("")
            self.set_status("Ready")

    async def _init_app(self) -> None:
        try:
            cfg_target = (
                self._config_path
                if self._config_path.exists()
                else Path("config/config.example.toml")
            )
            cfg = load_config(cfg_target)
            app = JarvisApp(cfg, console_only=True)
            app.owner = _WebOwnerChannel(self)
            app.audit.add_listener(self._on_audit_event)
            app.audit.write("startup", {"mode": "web", "model": cfg.llm.model, "port": self.port})
            await app.kill_switch.start()
            self._app = app
            self.set_status(f"Ready ({cfg.llm.model.split('/')[-1]})")
        except Exception as exc:
            self.set_status("Startup Error")
            self.add_message("System", f"Startup error: {exc}")
            return
        try:
            audio = SoundDeviceAudioInput(device=cfg.voice.mic_device or None)
            await audio.start()
            recorder = EnergyRecorder(audio, speech_threshold=250.0)
            stt = FasterWhisperSTT(
                model_size=cfg.voice.stt_model,
                device=cfg.voice.stt_device,
                compute_type=cfg.voice.stt_compute_type,
            )
            await asyncio.to_thread(stt.warm_up)
            self._audio = audio
            self._recorder = recorder
            self._stt = stt
            self._earcon = WinsoundEarcon()
            self._local_voice_ready = True
            self.set_status("Ready (Voice + Text)")
        except Exception:
            self.set_status("Ready")

    def _start_loop(self) -> None:
        def _runner() -> None:
            asyncio.set_event_loop(self._loop)
            self._loop.create_task(self._init_app())
            self._loop.run_forever()

        t = threading.Thread(target=_runner, name="jarvis-web-loop", daemon=True)
        t.start()

    def serve_forever(self) -> int:
        self._start_loop()
        server_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, data: dict[str, Any]) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                loaded = json.loads(raw.decode("utf-8"))
                return loaded if isinstance(loaded, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/" or self.path.startswith("/?"):
                    body = _HTML_PAGE.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith("/api/state"):
                    from urllib.parse import parse_qs, urlparse

                    qs = parse_qs(urlparse(self.path).query)
                    sid = (qs.get("session") or ["default"])[0]
                    try:
                        since = int((qs.get("since") or ["0"])[0])
                    except ValueError:
                        since = 0
                    self._send_json(HTTPStatus.OK, server_ref.get_state(since, session_id=sid))
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                data = self._read_json()
                sid = str(data.get("session") or "default")
                if self.path == "/api/chat":
                    text = str(data.get("text") or "").strip()
                    if text:
                        server_ref.submit_chat(text, session_id=sid)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/approve":
                    text = str(data.get("text") or "").strip()
                    if text:
                        server_ref.submit_approval(text, session_id=sid)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/stop":
                    server_ref.stop_active()
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/voice":
                    server_ref.submit_voice(session_id=sid)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        httpd = ThreadingHTTPServer((self.host, self.port), _Handler)
        print(f"Jarvis web UI running at http://{self.host}:{self.port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            httpd.server_close()
            if self._app is not None:
                asyncio.run_coroutine_threadsafe(self._app.kill_switch.stop(), self._loop)
            self._loop.call_soon_threadsafe(self._loop.stop)
        return 0


def run_web_mode(config_path: Path, *, host: str = "127.0.0.1", port: int = 8000) -> int:
    """Start the Jarvis web UI on http://<host>:<port>."""
    return JarvisWebServer(config_path, host=host, port=port).serve_forever()
