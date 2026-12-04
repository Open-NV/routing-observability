"""Serve the local observatory UI and bounded, same-origin APIs."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from .model import (MAX_RUNS, SPOOL, atomic_json, event_history, json_bytes, make_job,
                    metadata, read_json, replay_at, run_id)
from .store import connect, put_verified

STATIC = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
ROUTE = re.compile(r"/api/runs/([a-f0-9]{32})(?:/(history|replay|comparison))?")
PENDING = SPOOL / "pending"
STATUS = SPOOL / "status"
ARTIFACTS = SPOOL / "artifacts"
STORE = None
LOCK = Lock()


def lookup_job(key):
    for directory in (STATUS, PENDING):
        try:
            return read_json(directory / f"{key}.json")
        except FileNotFoundError:
            continue
    raise FileNotFoundError(key)


def get_run(key):
    document = STORE.get(key)
    if document is not None:
        return document
    with LOCK:
        document = read_json(ARTIFACTS / key / "run.json")
        put_verified(STORE, document)
        return document


def number(query, key, default=None):
    value = query.get(key)
    if value is None:
        return default
    if len(value) != 1 or not re.fullmatch("[0-9]{1,16}", value[0]):
        raise ValueError(f"Invalid {key}")
    return int(value[0])


class Handler(BaseHTTPRequestHandler):
    def send(self, status, raw, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(raw)

    def json(self, output, status=200):
        self.send(status, json_bytes(output), "application/json")

    def dispatch(self, method):
        try:
            host = self.headers.get("Host", "")
            if not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?", host):
                self.json({"error": "Use the local dashboard address."}, 403)
                return
            url = urlsplit(self.path)
            if method == "POST":
                self.deploy(url.path, host)
                return
            if url.path in ASSETS:
                file, content_type = ASSETS[url.path]
                self.send(200, (STATIC / file).read_bytes(), content_type)
                return
            query = parse_qs(url.query, max_num_fields=8)
            self.read_api(url.path, query)
        except FileNotFoundError:
            self.json({"error": "Run or deployment not found."}, 404)
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            self.json({"error": str(exc)}, 400)
        except BrokenPipeError:
            return
        except Exception as exc:
            print(f"API request failed: {type(exc).__name__}", flush=True)
            self.json({"error": "Storage or lab service is unavailable."}, 503)

    def deploy(self, path, host):
        if path != "/api/jobs":
            raise FileNotFoundError(path)
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + host:
            self.json({"error": "Use the dashboard to deploy a source."}, 403)
            return
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON configuration")
        size = int(self.headers.get("Content-Length", "0"))
        if not 1 <= size <= 1024:
            raise ValueError("Configuration exceeds the request limit")
        self.connection.settimeout(10)
        job = make_job(json.loads(self.rfile.read(size)))
        with LOCK:
            if sum(1 for _ in PENDING.glob("*.json")) >= 3 or sum(1 for _ in STATUS.glob("*.json")) >= MAX_RUNS:
                self.json({"error": "Deployment queue or saved-run limit reached."}, 409)
                return
            atomic_json(PENDING / f"{job['id']}.json", job)
        self.json({**job, "state": "queued"}, 202)

    def read_api(self, path, query):
        if path == "/api/health":
            self.json({"backend": STORE.name, "fixture_tests": "not-run"})
        elif path == "/api/jobs":
            keys = {p.stem for p in (*STATUS.glob("*.json"), *PENDING.glob("*.json"))}
            jobs = [lookup_job(key) for key in keys]
            self.json({"jobs": sorted(jobs, key=lambda job: job.get("created_ms", 0), reverse=True)})
        elif path.startswith("/api/jobs/"):
            key = run_id(path.rsplit("/", 1)[1])
            job = lookup_job(key)
            if job.get("state") == "complete":
                get_run(key)
            self.json({"state": "queued", **job})
        elif path == "/api/runs":
            known = {item["id"] for item in STORE.runs()}
            for status in STATUS.glob("*.json"):
                if status.stem not in known and read_json(status).get("state") == "complete":
                    get_run(run_id(status.stem))
            self.json({"runs": STORE.runs()})
        elif match := ROUTE.fullmatch(path):
            key, action = match.groups()
            document = get_run(key)
            if action == "history":
                page = number(query, "page", 0)
                self.json(event_history(document, number(query, "from"), number(query, "to"), page=page))
            elif action == "replay":
                self.json(replay_at(document, at=number(query, "at"), sequence=number(query, "sequence")))
            elif action == "comparison":
                self.json(document["report"])
            else:
                self.json({**metadata(document), "config": document["job"]["config"],
                           "checkpoints": document["checkpoints"]})
        else:
            raise FileNotFoundError(path)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


def main():
    global STORE
    STORE = connect()
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
