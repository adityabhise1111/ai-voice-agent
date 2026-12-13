from __future__ import annotations

import http.server
import json
import statistics
import subprocess
import threading
import time
from pathlib import Path

HTML = """<!doctype html>
<html>
<head><title>Jarvis V-12 Mock</title></head>
<body>
  <h1>Mock Chat</h1>
  <input id="search" type="text" aria-label="Search contacts" placeholder="Search" />
  <button id="send-btn" type="button">Send</button>
  <button id="stale-trigger" type="button" onclick="rerender()">Rerender</button>
  <div id="list"><button class="item">Item A</button></div>
  <div id="overlay" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:99;">Overlay</div>
  <script>
    function rerender() {
      document.getElementById('list').innerHTML = '<button class="item">Item B</button>';
    }
  </script>
</body>
</html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML.encode("utf-8"))

    def log_message(self, format: str, *args: object) -> None:
        return


def ab(args: list[str], timeout: float = 20.0) -> tuple[int, str, str, float]:
    repo_root = Path(__file__).resolve().parents[2]
    exe = repo_root / "node_modules" / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
    t0 = time.perf_counter()
    res = subprocess.run(
        [str(exe), "--session", "v12spike", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    dt = (time.perf_counter() - t0) * 1000.0
    return res.returncode, res.stdout.strip(), res.stderr.strip(), dt


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    samples_dir = repo_root / "docs" / "validation" / "V-12-samples"
    samples_dir.mkdir(parents=True, exist_ok=True)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/"

    try:
        # 1. Open URL (headless default for perf spike)
        rc, out, err, dt = ab(["open", url, "--json"])
        (samples_dir / "open.json").write_text(out or err, encoding="utf-8")
        print(f"open: rc={rc} {dt:.1f}ms")

        # 2. Capture samples
        samples = {}
        for name, cmd in [
            ("snapshot", ["snapshot", "-i", "-c", "--json"]),
            ("tab_list", ["tab", "list", "--json"]),
            ("get_url", ["get", "url", "--json"]),
            ("fill_ok", ["fill", "@e1", "hello", "--json"]),
            ("click_ok", ["click", "@e2", "--json"]),
            ("err_unknown_ref", ["click", "@e9999", "--json"]),
        ]:
            rc, out, err, dt = ab(cmd)
            raw = out if out else err
            (samples_dir / f"{name}.json").write_text(raw, encoding="utf-8")
            samples[name] = {"rc": rc, "ms": round(dt, 1), "sample": raw[:300]}

        # 3. Stale ref test: snapshot -> click rerender -> click old ref
        _, snap_out, _, _ = ab(["snapshot", "-i", "-c", "--json"])
        snap_data = json.loads(snap_out)
        refs = snap_data.get("data", {}).get("refs", {})
        item_ref = None
        rerender_ref = None
        for r, info in refs.items():
            if info.get("name") == "Item A":
                item_ref = f"@{r}"
            elif info.get("name") == "Rerender":
                rerender_ref = f"@{r}"
        if rerender_ref and item_ref:
            ab(["click", rerender_ref, "--json"])
            rc, out, err, dt = ab(["click", item_ref, "--json"])
            (samples_dir / "err_stale_ref.json").write_text(out or err, encoding="utf-8")
            samples["err_stale_ref"] = {"rc": rc, "ms": round(dt, 1), "sample": (out or err)[:300]}

        # 4. Perf timings (30 iterations each for fast reliable p50/p95; 100 if fast)
        timings: dict[str, dict[str, float]] = {}
        for label, cmd in [
            ("get_url", ["get", "url", "--json"]),
            ("snapshot_ic", ["snapshot", "-i", "-c", "--json"]),
            ("tab_list", ["tab", "list", "--json"]),
        ]:
            dts = []
            for _ in range(30):
                _, _, _, dt = ab(cmd)
                dts.append(dt)
            dts.sort()
            p50 = statistics.median(dts)
            p95 = dts[int(len(dts) * 0.95)]
            timings[label] = {
                "n": len(dts),
                "min_ms": round(dts[0], 1),
                "p50_ms": round(p50, 1),
                "p95_ms": round(p95, 1),
                "max_ms": round(dts[-1], 1),
            }
            print(f"perf {label}: {timings[label]}")

        # 5. Batch test
        batch_payload = json.dumps(
            [
                ["get", "url"],
                ["snapshot", "-i", "-c"],
                ["tab", "list"],
            ]
        )
        res_batch = subprocess.run(
            ["cmd", "/c", "npx", "agent-browser", "--session", "v12spike", "batch", "--json"],
            input=batch_payload,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        (samples_dir / "batch.json").write_text(res_batch.stdout or res_batch.stderr, encoding="utf-8")
        samples["batch"] = {
            "rc": res_batch.returncode,
            "sample": (res_batch.stdout or res_batch.stderr)[:300],
        }

        summary = {"timings": timings, "samples": samples}
        (samples_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print("V-12 spike complete.")
    finally:
        ab(["close", "--json"])
        server.shutdown()


if __name__ == "__main__":
    main()
