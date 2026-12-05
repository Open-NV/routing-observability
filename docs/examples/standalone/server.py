"""Read-only dashboard for portable, synthetic lab recordings."""
from http.server import ThreadingHTTPServer
from pathlib import Path

from prototype import server
from prototype.model import MAX_RUNS, metadata, read_json, validate_run


class SavedRuns:
    def __init__(self, directories):
        self.documents = {}
        for directory in directories:
            for path in sorted(directory.glob("*.json")):
                document = validate_run(read_json(path))
                key = document["job"]["id"]
                existing = self.documents.get(key)
                if existing is not None and existing != document:
                    raise ValueError(f"Conflicting capture ID {key}")
                self.documents[key] = document
                if len(self.documents) > MAX_RUNS:
                    raise ValueError(f"Load at most {MAX_RUNS} saved runs")

    def get(self, key):
        document = self.documents.get(key)
        if document is None:
            raise FileNotFoundError(key)
        return document

    def runs(self):
        return sorted((metadata(document) for document in self.documents.values()),
                      key=lambda row: (row["created_ms"], row["id"]), reverse=True)


class ReadOnlyHandler(server.Handler):
    def deploy(self, path, host):
        if path != "/api/jobs":
            raise FileNotFoundError(path)
        self.json({"error": "The standalone dashboard serves saved captures."}, 405)

    def read_api(self, path, query):
        if path == "/api/health":
            self.json({"backend": "replay-files", "fixture_tests": "not-run", "deploy_enabled": False})
        elif path == "/api/jobs":
            self.json({"jobs": []})
        elif path == "/api/runs":
            self.json({"runs": server.STORE.runs()})
        elif path.startswith("/api/jobs/"):
            raise FileNotFoundError(path)
        else:
            super().read_api(path, query)


if __name__ == "__main__":
    server.STORE = SavedRuns((Path("/opt/captures"), Path("/captures")))
    ThreadingHTTPServer(("0.0.0.0", 8080), ReadOnlyHandler).serve_forever()
