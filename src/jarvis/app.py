from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from jarvis.agent import RuntimeOrchestrator
from jarvis.config import JarvisConfig, load_config
from jarvis.contracts import (
    Adapters,
    ExecutionContext,
    TaskContext,
    ToolCall,
    UserRequest,
    new_id,
)
from jarvis.llm import create_llm_provider
from jarvis.observability import AuditWriter, setup_logging
from jarvis.safety import (
    JsonlActionLedger,
    RuntimeApprovalManager,
    RuntimeCancellationToken,
    RuntimeKillSwitch,
    RuntimePendingActionStore,
    RuntimePolicyEngine,
)
from jarvis.tools import RuntimeActionExecutor, RuntimeToolRegistry
from jarvis.voice import ConsoleOwnerChannel


class JarvisApp:
    """Composition root wiring config, observability, safety, tools, LLM, and orchestrator."""

    def __init__(
        self,
        config: JarvisConfig,
        *,
        console_only: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self.run_id = new_id()
        self.logger = setup_logging(config.general.log_dir)
        self.audit = AuditWriter(
            config.general.audit_log,
            run_id=self.run_id,
            log_message_bodies=config.safety.log_message_bodies,
        )
        self.ledger = JsonlActionLedger(
            config.general.ledger_path,
            duplicate_window_seconds=config.safety.duplicate_window_seconds,
        )
        self.recovered_records = self.ledger.recover_on_startup()
        self.pending = RuntimePendingActionStore()

        policy_path = Path(config.safety.policy_file)
        if not policy_path.exists():
            policy_path = Path("config/policy.example.toml")
        self.policy = RuntimePolicyEngine.from_file(
            policy_path,
            allowed_domains=config.browser.allowed_domains,
        )
        self.approvals = RuntimeApprovalManager(
            max_reprompts=config.safety.approval_max_reprompts,
        )
        self.kill_switch = RuntimeKillSwitch(
            kill_hotkey=config.voice.kill_hotkey,
            console_only=console_only,
        )
        self.registry = RuntimeToolRegistry()
        self.verifiers: dict[str, Any] = {}
        self.executor = RuntimeActionExecutor(
            registry=self.registry,
            policy=self.policy,
            approvals=self.approvals,
            verifiers=self.verifiers,
            audit=self.audit,
        )
        self.provider = create_llm_provider(config, transport=transport, audit=self.audit)
        self.fallback_providers = [
            create_llm_provider(config, model_override=m, transport=transport, audit=self.audit)
            for m in config.llm.fallback_models
        ]
        self.adapters = Adapters()
        self.owner = ConsoleOwnerChannel()

        self._active_token: RuntimeCancellationToken | None = None

        def _ectx_factory(call: ToolCall) -> ExecutionContext:
            tok = self._active_token or RuntimeCancellationToken()
            return ExecutionContext(
                task_id=call.id,
                tool_call_id=call.id,
                cancel=tok,
                adapters=self.adapters,
                owner=self.owner,
                ledger=self.ledger,
                pending=self.pending,
                config=self.config,
            )

        self.orchestrator = RuntimeOrchestrator(
            config=self.config,
            provider=self.provider,
            registry=self.registry,
            executor=self.executor,
            ectx_factory=_ectx_factory,
            fallback_providers=self.fallback_providers,
        )

    async def handle_text(self, text: str) -> str:
        tok = RuntimeCancellationToken()
        self._active_token = tok
        self.kill_switch.bind_task(tok)
        try:
            now = datetime.now(UTC)
            req = UserRequest(
                task_id=new_id(),
                text=text,
                source="console",
                received_at=now,
            )
            ctx = TaskContext(
                task_id=req.task_id,
                request=req,
                started_at=now,
                deadline=now + timedelta(seconds=self.config.llm.max_wall_seconds),
                cancel=tok,
                last_task_summary=self.orchestrator.last_task_summary,
            )
            res = await self.orchestrator.handle(req, ctx, self.owner)
            return res.spoken_summary
        finally:
            self.kill_switch.unbind_task()
            self._active_token = None


async def run_text_mode(config_path: Path, *, console_only: bool = True) -> int:
    cfg_target = config_path if config_path.exists() else Path("config/config.example.toml")
    cfg = load_config(cfg_target)
    app = JarvisApp(cfg, console_only=console_only)
    app.audit.write("startup", {"mode": "text", "model": cfg.llm.model})
    await app.kill_switch.start()
    print("Jarvis text mode ready. Type a request or 'exit' to quit.", flush=True)
    try:
        while True:
            line = await asyncio.to_thread(input, "You> ")
            text = line.strip()
            if not text:
                continue
            if text.lower() in {"exit", "quit"}:
                break
            reply = await app.handle_text(text)
            print(f"Jarvis: {reply}", flush=True)
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        await app.kill_switch.stop()
        app.audit.write("shutdown", {"mode": "text"})
    return 0
