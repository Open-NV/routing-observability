"""Serve the local observatory UI and bounded, same-origin APIs."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from . import ospf
from .as_scope import ASFilter, as_inventory
from .model import (MAX_RUNS, SPOOL, atomic_json, event_history, job_paths, json_bytes, make_job,
                    metadata, read_json, replay_at, run_id)
from .prefix_lookup import investigate
from .store import connect, put_verified

STATIC = Path(__file__).parent / "static"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/prefix.js": ("prefix.js", "text/javascript")}
ROUTE = re.compile(r"/api/runs/([a-f0-9]{32})(?:/(history|replay|comparison|prefix))?")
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


def as_query(query):
    asn = number(query, "asn")
    modes = query.get("as_match", ["peer"])
    if len(modes) != 1 or (asn is None and "as_match" in query):
        raise ValueError("Choose one AS match mode with an ASN")
    return ASFilter(asn, modes[0]) if asn is not None else None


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
            query = parse_qs(url.query, keep_blank_values=True, max_num_fields=8)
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
            if len(job_paths(PENDING)) >= 3 or len(job_paths(STATUS)) >= MAX_RUNS:
                self.json({"error": "Deployment queue or saved-run limit reached."}, 409)
                return
            atomic_json(PENDING / f"{job['id']}.json", job)
        self.json({**job, "state": "queued"}, 202)

    def read_api(self, path, query):
        if path == "/api/health":
            self.json({"backend": STORE.name, "fixture_tests": "not-run", "deploy_enabled": True})
        elif path == "/api/jobs":
            keys = {p.stem for p in (*job_paths(STATUS), *job_paths(PENDING))}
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
            for status in job_paths(STATUS):
                if status.stem not in known and read_json(status).get("state") == "complete":
                    get_run(run_id(status.stem))
            self.json({"runs": STORE.runs()})
        elif match := ROUTE.fullmatch(path):
            key, action = match.groups()
            document = get_run(key)
            info = metadata(document)
            is_ospf = info["profile"] == ospf.PROFILE
            if action in ("history", "replay"):
                as_filter = as_query(query)
                areas = query.get("area", [])
                if is_ospf and (len(areas) != 1 or as_filter is not None):
                    raise ValueError("Choose one OSPF area for this capture")
                if not is_ospf and areas:
                    raise ValueError("This capture contains BGP observations")
                area = ospf.ospf_area(areas[0]) if is_ospf else None
            if action == "history":
                page = number(query, "page", 0)
                self.json(event_history(document, number(query, "from"), number(query, "to"),
                                        page=page, as_filter=as_filter, area=area))
            elif action == "replay":
                time_query = {"at": number(query, "at"), "sequence": number(query, "sequence")}
                result = (ospf.replay_at(document, area, **time_query) if is_ospf else
                          replay_at(document, as_filter=as_filter, **time_query))
                self.json(result)
            elif action == "prefix":
                values = query.get("q", [])
                if len(values) != 1:
                    raise ValueError("Choose one IPv4 prefix or address")
                self.json(investigate(document, values[0], at=number(query, "at"),
                                      sequence=number(query, "sequence")))
            elif action == "comparison":
                self.json(document["report"])
            else:
                catalog = (ospf.catalog(document) if is_ospf else
                           {"checkpoints": document["checkpoints"], **as_inventory(document["bundle"]["payload"])})
                self.json({**info, "config": document["job"]["config"], **catalog})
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
