"""Local dashboard: browse scraped listings ranked by commute, tweak the search, re-scrape.

    python dashboard.py            # then open http://localhost:8765 (or the Tailscale IP); /map is the map page

Scrapes run as a `run.py` subprocess, so a stuck browser can be killed and resumed
without taking the dashboard down. Nothing here needs a build step or extra packages.
"""
import argparse
import gzip
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_BASE = os.path.dirname(os.path.abspath(__file__))
_OUT = os.path.join(_BASE, "output")
DATA = os.path.join(_OUT, "dashboard_data.json")
MARKS = os.path.join(_OUT, "marks.json")        # shortlist / hidden / notes / viewing times, shared by all devices
SETTINGS = os.path.join(_OUT, "dashboard_settings.json")
LOG = os.path.join(_OUT, "run.log")

STALL_SECONDS = 300   # no output for this long = stuck: kill and resume
MAX_RESTARTS = 3

PIDFILE = os.path.join(_OUT, "run.pid")         # lets a restarted dashboard re-adopt a running scrape

PAGES = {"/": "dashboard.html", "/map": "map.html", "/shared.js": "shared.js"}

_lock = threading.Lock()
_state = {"running": False, "proc": None, "pid": None, "started": None, "finished": None,
          "returncode": None, "restarts": 0, "stop": False, "log_start": 0}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, value):
    os.makedirs(_OUT, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(path + ".tmp", path)


def maps_key() -> str:
    """Google Maps key for the map page, which runs in the browser: everyone who can open the
    dashboard can read it. output/google_maps_browser_key.txt (a key restricted to this site and
    the Maps JavaScript API) wins over the unrestricted key the route planner uses."""
    for name in ("google_maps_browser_key.txt", "google_maps_key.txt"):
        try:
            with open(os.path.join(_OUT, name), encoding="utf-8") as f:
                key = f.read().strip()
        except OSError:
            continue
        if re.fullmatch(r"[\w-]+", key):
            return key
    return ""


def build_command(p: dict) -> list[str]:
    """Validated run.py argv from a dashboard request. Raises ValueError on bad input."""
    def num(key, lo, hi, optional=False):
        v = p.get(key)
        if v in (None, "") and optional:
            return ""
        v = int(v)
        if not lo <= v <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
        return v

    listing_type = p.get("listing_type", "rent")
    groups = p.get("groups") or ["N", "H"]
    arrive_by = p.get("arrive_by", "09:00")
    if listing_type not in ("rent", "sale"):
        raise ValueError("listing_type must be rent or sale")
    if not set(groups) <= {"N", "H", "L"}:
        raise ValueError("groups must be N, H or L")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", arrive_by):
        raise ValueError("arrive_by must be HH:MM")

    cmd = [sys.executable, "-u", os.path.join(_BASE, "run.py"),
           "--listing-type", listing_type, "--property-group", *groups, "--property-types",
           "--min-price", str(num("min_price", 0, 10**9, optional=True)),
           "--max-price", str(num("max_price", 0, 10**9, optional=True)),
           "--bedrooms", *map(str, range(num("min_beds", 1, 5), 6)),
           "--bathrooms", *map(str, range(num("min_baths", 1, 5), 6)),
           "--min-build-year", "", "--max-build-year", "", "--island-wide", "--arrive-by", arrive_by]
    offices = [(str(o.get("name", "")).strip(), str(o.get("address", "")).strip())
               for o in p.get("offices") or []]
    offices = [(n, a) for n, a in offices if n and a]
    for name, address in offices:
        if "=" in name or len(name) > 60 or len(address) > 200:
            raise ValueError("office names cannot contain '=' (max 60 chars; address max 200)")
        cmd += ["--office", f"{name}={address}"]
    if not offices:
        cmd.append("--no-commute")
    if p.get("skip_scrape"):
        cmd.append("--skip-scrape")
    return cmd


def _log_lines() -> list[str]:
    """Lines the current (or last) run has written, newest last."""
    try:
        with open(LOG, "rb") as f:
            f.seek(max(_state["log_start"], os.path.getsize(LOG) - 300_000))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _log(message: str):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(message + "\n")


def _supervise(cmd: list[str], adopt_pid: int | None = None):
    """Run cmd to completion. A run that goes silent is killed and restarted — run.py
    resumes from its checkpoint / append-only log, so nothing is fetched twice.

    The run writes straight to the log file and its PID is recorded, so it survives a
    dashboard restart; the new dashboard process picks it up again (adopt_pid)."""
    while True:
        proc = None
        if adopt_pid:
            pid, adopt_pid = adopt_pid, None
        else:
            with open(LOG, "a", encoding="utf-8") as logfile:
                proc = subprocess.Popen(cmd, cwd=_BASE, stdout=logfile, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            pid = proc.pid
        with _lock:
            _state.update(proc=proc, pid=pid)
        _write_json(PIDFILE, {"pid": pid, "cmd": cmd, "log_start": _state["log_start"],
                              "started": _state["started"], "restarts": _state["restarts"]})
        last_change, last_size, stalled = time.time(), -1, False
        while (proc.poll() is None) if proc else _alive(pid):
            time.sleep(2)
            size = os.path.getsize(LOG) if os.path.exists(LOG) else 0
            if size != last_size:
                last_size, last_change = size, time.time()
            elif time.time() - last_change > STALL_SECONDS:
                stalled = True
                try:
                    os.killpg(pid, signal.SIGKILL)  # the run leads its own process group: takes the browser too
                except OSError:
                    pass
                time.sleep(1)
        # an adopted run has no exit code to read: its last lines say whether it finished cleanly
        tail = _log_lines()[-200:]
        done = any("runner: DONE" in l for l in tail) and not any("INCOMPLETE scrape" in l for l in tail)
        code = proc.returncode if proc else (0 if done else 1)
        with _lock:
            retry = (stalled or code != 0) and not _state["stop"] and _state["restarts"] < MAX_RESTARTS
            if retry:
                _state["restarts"] += 1
            else:
                _state.update(running=False, proc=None, pid=None, finished=time.time(), returncode=code)
        if not retry:
            try:
                os.remove(PIDFILE)
            except OSError:
                pass
            return
        why = f"no output for {STALL_SECONDS}s" if stalled else f"exit code {code}"
        _log(f"WATCHDOG: {why} — restarting to resume ({_state['restarts']}/{MAX_RESTARTS})")
        time.sleep(30)  # give Cloudflare a moment before trying again


def start_run(params: dict) -> str | None:
    """Start a scrape. Returns an error message, or None when started."""
    cmd = build_command(params)
    with _lock:
        if _state["running"]:
            return "A run is already in progress"
        os.makedirs(_OUT, exist_ok=True)
        _state.update(running=True, started=time.time(), finished=None, returncode=None, restarts=0,
                      stop=False, log_start=os.path.getsize(LOG) if os.path.exists(LOG) else 0)
    settings = _read_json(SETTINGS, {})
    if not params.get("skip_scrape"):
        settings["last_scrape"] = time.time()
    _write_json(SETTINGS, {**settings, "params": {**params, "skip_scrape": False}})
    threading.Thread(target=_supervise, args=(cmd,), daemon=True).start()
    return None


def adopt_running():
    """After a dashboard restart: keep supervising a scrape that is still going."""
    info = _read_json(PIDFILE, None)
    if info and _alive(info["pid"]):
        _state.update(running=True, started=info.get("started"), restarts=info.get("restarts", 0),
                      log_start=info.get("log_start", 0))
        threading.Thread(target=_supervise, args=(info["cmd"], info["pid"]), daemon=True).start()


def stop_run():
    with _lock:
        _state["stop"] = True
        if _state["pid"]:
            try:
                os.kill(_state["pid"], signal.SIGINT)  # like Ctrl+C: checkpoint, then export what it has
            except OSError:
                pass


def status() -> dict:
    with _lock:
        s = {k: _state[k] for k in ("running", "started", "finished", "returncode", "restarts")}
    log = _log_lines() if s["started"] else []
    progress = None
    for line in reversed(log):
        m = re.search(r"PROGRESS (\w+) (\d+)/(\d+)", line)
        if m:
            progress = {"phase": m.group(1), "done": int(m.group(2)), "total": int(m.group(3))}
            break
    settings = _read_json(SETTINGS, {})
    quiet = ("No Cloudflare challenge found", "Fetched (200)")
    return {**s, "progress": progress, "auto_hours": settings.get("auto_hours", 0), "daily_at": settings.get("daily_at", ""),
            "last_scrape": settings.get("last_scrape"),
            "data_mtime": os.path.getmtime(DATA) if os.path.exists(DATA) else None,
            "log": [l[:300] for l in log if not any(q in l for q in quiet)][-40:]}


def daily_due(at: str, last_scrape: float, now: float) -> bool:
    """True once today's HH:MM has passed and no scrape has started since. Checked every
    minute, so a Mac that was asleep at that time catches up when it wakes."""
    if not at:
        return False
    due = time.mktime(time.strptime(time.strftime("%Y-%m-%d ", time.localtime(now)) + at, "%Y-%m-%d %H:%M"))
    return last_scrape < due <= now


def _auto_refresh():
    """Re-scrape with the last-used search daily at `daily_at` and/or every `auto_hours` hours."""
    while True:
        time.sleep(60)
        s = _read_json(SETTINGS, {})
        hours, params, last = s.get("auto_hours", 0), s.get("params"), s.get("last_scrape", 0)
        if params and (daily_due(s.get("daily_at", ""), last, time.time())
                       or (hours and time.time() - last > hours * 3600)):
            try:
                start_run(params)
            except ValueError:
                pass


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype="application/json", code=200, headers=()):
        if len(body) > 2000 and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(body, 5)
            headers = (*headers, ("Content-Encoding", "gzip"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, code=200):
        self._send(json.dumps(value).encode(), code=code)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in PAGES:
            with open(os.path.join(_BASE, PAGES[path]), "rb") as f:
                body = f.read()
            if path == "/map":
                body = body.replace(b"__MAPS_KEY__", maps_key().encode())
            self._send(body, ("text/javascript" if path.endswith(".js") else "text/html") + "; charset=utf-8")
        elif path == "/api/data":
            data = _read_json(DATA, {"rows": []})
            data["marks"] = _read_json(MARKS, {})
            self._json(data)
        elif path == "/api/status":
            self._json(status())
        elif path == "/api/excel":
            excel = _read_json(DATA, {}).get("excel", "")
            if not os.path.isfile(excel):
                return self._json({"error": "No Excel export yet"}, 404)
            with open(excel, "rb") as f:
                self._send(f.read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           headers=[("Content-Disposition", 'attachment; filename="listings.xlsx"')])
        else:
            self._json({"error": "Not found"}, 404)

    def do_POST(self):
        # Requiring JSON blocks cross-site form posts from other pages in the browser
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self._json({"error": "Content-Type must be application/json"}, 415)
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000)))
            if self.path == "/api/run":
                error = start_run(body)
                return self._json({"error": error} if error else {"ok": True}, 409 if error else 200)
            if self.path == "/api/stop":
                stop_run()
                return self._json({"ok": True})
            if self.path == "/api/mark":   # {"id": 123, "mark": "fav"|"hide"|null, "note": str, "viewing": str}
                if body.get("mark") not in ("fav", "hide", None):
                    raise ValueError("mark must be fav, hide or null")
                entry = {"mark": body.get("mark"), "note": str(body.get("note") or "")[:2000],
                         "viewing": str(body.get("viewing") or "")[:40]}
                with _lock:
                    marks = _read_json(MARKS, {})
                    marks.pop(str(int(body["id"])), None)
                    if any(entry.values()):
                        marks[str(int(body["id"]))] = entry
                    _write_json(MARKS, marks)
                return self._json({"ok": True})
            if self.path == "/api/settings":   # {"auto_hours": 0 | 3 | 6 | 12 | 24, "daily_at": "HH:MM" | ""}
                new = {k: body[k] for k in ("auto_hours", "daily_at") if k in body}
                if new.get("auto_hours", 0) not in (0, 3, 6, 12, 24):
                    raise ValueError("auto_hours must be 0, 3, 6, 12 or 24")
                if not re.fullmatch(r"(([01]\d|2[0-3]):[0-5]\d)?", new.get("daily_at", "")):
                    raise ValueError("daily_at must be HH:MM or empty")
                _write_json(SETTINGS, {**_read_json(SETTINGS, {}), **new})
                return self._json({"ok": True})
            self._json({"error": "Not found"}, 404)
        except (ValueError, KeyError, TypeError) as e:
            self._json({"error": str(e)}, 400)

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description="PropertyGuru commute dashboard")
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = reachable over Tailscale/LAN")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    os.makedirs(_OUT, exist_ok=True)
    adopt_running()
    threading.Thread(target=_auto_refresh, daemon=True).start()
    print(f"Dashboard on http://{args.host}:{args.port}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
