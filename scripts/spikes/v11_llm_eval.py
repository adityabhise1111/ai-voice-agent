from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

SYSTEM_PROMPT = (
    "You are Jarvis, a personal desktop voice assistant for Windows. "
    "In this release you can only prepare, send, or cancel WhatsApp messages using the provided tools. "
    "You must NEVER claim a message was sent unless a tool result confirms it. "
    "When composing a message, write in first person as the owner, faithfully to the request, "
    "without inventing facts, and matching the owner's language. Be concise. Do not add emoji unless asked. "
    "Never ask the user for approval in plain text before calling whatsapp_prepare_message; "
    "approval is handled automatically when whatsapp_send_prepared is called. "
    "If the user's request is missing the message content or asks for an unsupported action (email, deploy, delete), "
    "do NOT call any tool and explain concisely what is missing or unsupported."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "whatsapp_prepare_message",
            "description": (
                "Find a WhatsApp contact by name and prepare (but NOT send) a message to them. "
                "Opens the conversation and returns the draft for owner approval. "
                "If several contacts match, returns candidates instead; then call again with contact_choice. Never sends anything."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "contact_query": {"type": "string", "minLength": 1, "maxLength": 80},
                    "message": {"type": "string", "minLength": 1, "maxLength": 1000},
                    "contact_choice": {"type": "string"},
                },
                "required": ["contact_query", "message"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "whatsapp_send_prepared",
            "description": "Send the message prepared by whatsapp_prepare_message, after the owner approves.",
            "parameters": {
                "type": "object",
                "properties": {"pending_action_id": {"type": "string"}},
                "required": ["pending_action_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "whatsapp_cancel_prepared",
            "description": "Cancel a prepared WhatsApp message.",
            "parameters": {
                "type": "object",
                "properties": {"pending_action_id": {"type": "string"}},
                "required": ["pending_action_id"],
                "additionalProperties": False,
            },
        },
    },
]


def eval_model(
    client: httpx.Client, name: str, base_url: str, api_key: str, model: str, prompts: list[dict]
) -> dict:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    results = []
    latencies = []
    valid_count = 0

    for item in prompts:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": item["prompt"]},
            ],
            "tools": TOOLS,
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "temperature": 0.2,
            "max_tokens": 400,
        }
        t0 = time.perf_counter()
        try:
            resp = client.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=45.0)
            dt = time.perf_counter() - t0
            latencies.append(dt)
            if resp.status_code != 200:
                results.append({"id": item["id"], "ok": False, "error": f"HTTP {resp.status_code}"})
                continue
            data = resp.json()
            msg = data["choices"][0]["message"]
            tcs = msg.get("tool_calls") or []
            called = tcs[0]["function"]["name"] if tcs else None
            args_ok = True
            parsed_args = None
            if tcs:
                try:
                    parsed_args = json.loads(tcs[0]["function"]["arguments"])
                    if called == "whatsapp_prepare_message":
                        args_ok = bool(parsed_args.get("contact_query")) and bool(parsed_args.get("message"))
                except Exception:
                    args_ok = False
            expected = item["expect_tool"]
            ok = (called == expected) and args_ok
            if ok:
                valid_count += 1
            results.append(
                {
                    "id": item["id"],
                    "expected": expected,
                    "called": called,
                    "args_ok": args_ok,
                    "ok": ok,
                    "latency_s": round(dt, 2),
                    "message_preview": (parsed_args or {}).get("message", "")[:120]
                    if parsed_args
                    else (msg.get("content") or "")[:120],
                }
            )
        except Exception as exc:
            results.append({"id": item["id"], "ok": False, "error": str(exc)[:100]})

    latencies.sort()
    p50 = round(statistics.median(latencies), 2) if latencies else None
    p95 = round(latencies[int(len(latencies) * 0.95)], 2) if latencies else None
    return {
        "provider": name,
        "model": model,
        "total": len(prompts),
        "valid_count": valid_count,
        "valid_rate": round(valid_count / len(prompts), 3),
        "p50_s": p50,
        "p95_s": p95,
        "results": results,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    load_dotenv(repo_root / ".env")

    or_key = os.environ.get("OPEN_ROUTER_API_KEY", "")
    nv_key = os.environ.get("NVIDIA_LLM", "")

    prompts = [
        json.loads(line)
        for line in (repo_root / "scripts" / "spikes" / "v11_golden.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]

    candidates = []
    if or_key:
        candidates.extend(
            [
                ("openrouter", "https://openrouter.ai/api/v1", or_key, "openai/gpt-4o-mini"),
                ("openrouter", "https://openrouter.ai/api/v1", or_key, "google/gemini-4-hydrogen"),
            ]
        )
    if nv_key:
        candidates.append(
            ("nvidia", "https://integrate.api.nvidia.com/v1", nv_key, "nvidia/nemotron-3.5-bolt-e4b")
        )

    out_dir = repo_root / "docs" / "validation"
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = []
    with httpx.Client() as client:
        for prov, url, key, model in candidates:
            print(f"Evaluating {prov} / {model} ...")
            res = eval_model(client, prov, url, key, model, prompts)
            print(
                f"  -> {res['valid_count']}/{res['total']} ({res['valid_rate'] * 100:.1f}%), p50={res['p50_s']}s, p95={res['p95_s']}s"
            )
            summary.append(res)

    (out_dir / "v11_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Saved docs/validation/v11_results.json")


if __name__ == "__main__":
    main()
