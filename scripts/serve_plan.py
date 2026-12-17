"""Zero-downtime local HTTP server for album-plan.html with atomic disk auto-save to marks.json.

Usage (from inside an album folder):
    python3 serve_plan.py                  # reuse stable port from .plan_server.json (or pick one)
    python3 serve_plan.py --port 8765      # prefer a specific port
    python3 serve_plan.py --dir /path/to/album

Features:
- Remembers its port in .plan_server.json and reuses it across restarts (falls back cleanly if busy).
- If another healthy serve_plan.py is already serving the same album directory, prints its URL and exits.
- Exposes GET /api/marks and POST /api/marks persisting marks atomically to marks.json in the album folder
  (keyed by STORE_KEY so marks survive port changes while new review rounds stay clean).
- Exposes optional GET/POST /api/picabook/progress and /api/picabook/pushed (with CORS for editor.picabook.co.il)
  so scripts/picabook_apply.js can persist checkpoint/resume and diff snapshots straight to ready/.
- Adds Cache-Control: no-store on HTML and API responses so plan rebuilds appear immediately on reload.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import sys
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

SERVER_STATE_FILE = ".plan_server.json"
MARKS_FILE = "marks.json"
ALLOWED_CORS_ORIGINS = {
    "https://editor.picabook.co.il",
    "https://www.picabook.co.il",
}
_FILE_LOCK = threading.Lock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def atomic_write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json_safe(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def detect_html_file(album_dir: str, cli_html: str = "") -> str:
    if cli_html:
        return cli_html
    cfg = os.path.join(album_dir, "album_config.py")
    if os.path.exists(cfg):
        try:
            text = open(cfg, encoding="utf-8").read()
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("OUTPUT_HTML") and "=" in s:
                    val = s.split("=", 1)[1].split("#", 1)[0].strip().strip("\"'")
                    if val:
                        return val
        except Exception:
            pass
    return "album-plan.html"


def deterministic_port(album_dir: str) -> int:
    digest = hashlib.sha1(os.path.abspath(album_dir).encode("utf-8")).digest()
    return 8120 + (int.from_bytes(digest[:2], "big") % 780)  # 8120..8899


def check_existing_server(album_dir: str, port: int) -> dict[str, Any] | None:
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.6) as resp:
            if resp.status != 200:
                return None
            info = json.loads(resp.read().decode("utf-8"))
            if info.get("ok") and os.path.realpath(str(info.get("album_dir", ""))) == os.path.realpath(album_dir):
                return info
    except Exception:
        return None
    return None


def bind_stable_server(album_dir: str, preferred_port: int, handler_cls: type) -> ThreadingHTTPServer:
    candidates = [preferred_port] + [preferred_port + i for i in range(1, 41)] + [0]
    last_err: Exception | None = None
    for port in candidates:
        try:
            class ReusableThreadingHTTPServer(ThreadingHTTPServer):
                allow_reuse_address = True
                daemon_threads = True

            srv = ReusableThreadingHTTPServer(("127.0.0.1", port), handler_cls)
            return srv
        except OSError as exc:
            last_err = exc
            continue
    raise SystemExit(f"Could not bind localhost HTTP server: {last_err}")


def make_handler(album_dir: str, html_file: str, port_holder: list[int]) -> type:
    marks_path = os.path.join(album_dir, MARKS_FILE)
    progress_path = os.path.join(album_dir, "ready", "picabook_progress.json")
    pushed_path = os.path.join(album_dir, "ready", "picabook_pushed.json")

    class PlanHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=album_dir, **kwargs)

        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep stdout/stderr quiet for normal polling; log non-200 or API writes briefly
            try:
                status = str(args[1]) if len(args) > 1 else ""
                req = str(args[0]) if args else ""
                if status.startswith(("4", "5")) or "POST /api/" in req:
                    sys.stderr.write(f"[serve_plan] {req} -> {status}\n")
            except Exception:
                pass

        def _cors_origin(self) -> str:
            origin = (self.headers.get("Origin") or "").strip()
            if origin in ALLOWED_CORS_ORIGINS or origin.startswith(("http://127.0.0.1:", "http://localhost:")):
                return origin
            return ""

        def _send_cors(self) -> None:
            origin = self._cors_origin()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Vary", "Origin")

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._send_cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Any:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 20 * 1024 * 1024:
                raise ValueError("Payload too large")
            raw = self.rfile.read(length) if length > 0 else b""
            return json.loads(raw.decode("utf-8") or "{}")

        def end_headers(self) -> None:
            # Prevent stale browser caching of rebuilt HTML / JSON files
            path = urlparse(self.path).path.lower()
            if path.endswith((".html", ".json", ".js", ".css")):
                self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/" or path == "":
                self.send_response(302)
                self.send_header("Location", "/" + html_file.lstrip("/"))
                self.end_headers()
                return

            if path == "/favicon.ico" and not os.path.exists(os.path.join(album_dir, "favicon.ico")):
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path == "/api/health":
                doc = read_json_safe(marks_path, {}) or {}
                self._send_json({
                    "ok": True,
                    "album_dir": os.path.abspath(album_dir),
                    "html_file": html_file,
                    "port": port_holder[0],
                    "pid": os.getpid(),
                    "marks_exists": os.path.exists(marks_path),
                    "store_key": doc.get("store_key", ""),
                    "updated_at": doc.get("updated_at"),
                })
                return

            if path == "/api/marks":
                key = (qs.get("key") or [""])[0].strip()
                with _FILE_LOCK:
                    doc = read_json_safe(marks_path, None)
                if not isinstance(doc, dict):
                    self._send_json({"ok": True, "store_key": key, "marks": {}, "updated_at": None, "marks_text": ""})
                    return
                if key:
                    by_key = doc.get("by_key") if isinstance(doc.get("by_key"), dict) else {}
                    if key in by_key and isinstance(by_key[key], dict):
                        entry = by_key[key]
                        self._send_json({
                            "ok": True,
                            "store_key": key,
                            "marks": entry.get("marks") or {},
                            "updated_at": entry.get("updated_at"),
                            "marks_text": entry.get("marks_text", ""),
                        })
                        return
                    if doc.get("store_key") == key:
                        self._send_json({
                            "ok": True,
                            "store_key": key,
                            "marks": doc.get("marks") or {},
                            "updated_at": doc.get("updated_at"),
                            "marks_text": doc.get("marks_text", ""),
                        })
                        return
                    # Different STORE_KEY (new review round): return clean empty marks
                    self._send_json({"ok": True, "store_key": key, "marks": {}, "updated_at": None, "marks_text": ""})
                    return
                self._send_json({"ok": True, **doc})
                return

            if path == "/api/picabook/progress":
                with _FILE_LOCK:
                    doc = read_json_safe(progress_path, {})
                self._send_json({"ok": True, "progress": doc})
                return

            if path == "/api/picabook/pushed":
                with _FILE_LOCK:
                    doc = read_json_safe(pushed_path, {})
                self._send_json({"ok": True, "pushed": doc})
                return

            super().do_GET()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/marks":
                try:
                    payload = self._read_json_body()
                    if not isinstance(payload, dict):
                        raise ValueError("Expected JSON object")
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return

                if "marks" in payload and isinstance(payload["marks"], dict):
                    store_key = str(payload.get("store_key") or "default")
                    marks = payload["marks"]
                    marks_text = str(payload.get("marks_text") or "")
                    client_ts = payload.get("updated_at")
                else:
                    store_key = "default"
                    marks = payload
                    marks_text = ""
                    client_ts = None

                now_iso = str(client_ts or utc_now_iso())
                with _FILE_LOCK:
                    existing = read_json_safe(marks_path, {})
                    if not isinstance(existing, dict):
                        existing = {}
                    by_key = existing.get("by_key")
                    if not isinstance(by_key, dict):
                        by_key = {}
                    by_key[store_key] = {
                        "updated_at": now_iso,
                        "marks": marks,
                        "marks_text": marks_text,
                    }
                    doc = {
                        "schema_version": 2,
                        "store_key": store_key,
                        "updated_at": now_iso,
                        "marks": marks,
                        "marks_text": marks_text,
                        "by_key": by_key,
                    }
                    atomic_write_json(marks_path, doc)

                self._send_json({
                    "ok": True,
                    "store_key": store_key,
                    "updated_at": now_iso,
                    "count": len(marks),
                    "file": MARKS_FILE,
                })
                return

            if path == "/api/picabook/progress":
                try:
                    payload = self._read_json_body()
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return
                with _FILE_LOCK:
                    atomic_write_json(progress_path, payload)
                self._send_json({"ok": True, "file": "ready/picabook_progress.json"})
                return

            if path == "/api/picabook/pushed":
                try:
                    payload = self._read_json_body()
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return
                with _FILE_LOCK:
                    atomic_write_json(pushed_path, payload)
                self._send_json({"ok": True, "file": "ready/picabook_pushed.json"})
                return

            self._send_json({"ok": False, "error": "Unknown endpoint"}, status=404)

    return PlanHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve album-plan.html locally with auto-save to marks.json")
    parser.add_argument("--dir", default=".", help="Album directory to serve (default: current directory)")
    parser.add_argument("--port", type=int, default=0, help="Preferred localhost port (default: saved in .plan_server.json)")
    parser.add_argument("--html", default="", help="Default HTML file to open (default: OUTPUT_HTML or album-plan.html)")
    parser.add_argument("--restart", action="store_true", help="Bind a fresh server even if .plan_server.json points to a live one")
    args = parser.parse_args()

    album_dir = os.path.abspath(args.dir)
    if not os.path.isdir(album_dir):
        sys.exit(f"Album directory not found: {album_dir}")

    html_file = detect_html_file(album_dir, args.html)
    state_path = os.path.join(album_dir, SERVER_STATE_FILE)
    prev = read_json_safe(state_path, {}) or {}
    saved_port = int(prev.get("port") or 0) if isinstance(prev, dict) else 0

    # If a healthy serve_plan.py is already serving this exact album directory, reuse it!
    probe_port = args.port or saved_port
    if probe_port and not args.restart:
        live = check_existing_server(album_dir, probe_port)
        if live:
            url = f"http://127.0.0.1:{probe_port}/{html_file.lstrip('/')}"
            print(f"Planner server already running for this album: {url} (pid={live.get('pid')})")
            return

    preferred = args.port or saved_port or deterministic_port(album_dir)
    port_holder = [preferred]
    handler_cls = make_handler(album_dir, html_file, port_holder)
    server = bind_stable_server(album_dir, preferred, handler_cls)
    actual_port = int(server.server_address[1])
    port_holder[0] = actual_port

    url = f"http://127.0.0.1:{actual_port}/{html_file.lstrip('/')}"
    state = {
        "host": "127.0.0.1",
        "port": actual_port,
        "url": url,
        "pid": os.getpid(),
        "album_dir": album_dir,
        "html_file": html_file,
        "marks_file": MARKS_FILE,
        "started_at": utc_now_iso(),
    }
    atomic_write_json(state_path, state)
    print(f"Serving album planner: {url}")
    print(f"Disk auto-save active -> {os.path.join(album_dir, MARKS_FILE)} (state: {SERVER_STATE_FILE})", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped planner server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
