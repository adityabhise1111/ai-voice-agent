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

_HTML_PAGE = Path(__file__).with_name('web_ui.html').read_text(encoding='utf-8')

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
