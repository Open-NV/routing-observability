"""Independent PostgreSQL and ClickHouse adapters for immutable lab runs."""
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .model import HISTORY_LIMIT, MAX_RUNS, json_bytes, metadata, validate_run


class Postgres:
    name = "postgres"

    def __init__(self, uri):
        import psycopg

        self.connect = lambda: psycopg.connect(uri, connect_timeout=4)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS observed_runs (
                run_id text PRIMARY KEY, label text NOT NULL, created_ms bigint NOT NULL,
                from_ms bigint NOT NULL, to_ms bigint NOT NULL, data jsonb NOT NULL)""")

    def get(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT data FROM observed_runs WHERE run_id = %s", (run_id,)).fetchone()
        return None if row is None else row[0]

    def put(self, meta, document):
        with self.connect() as db:
            db.execute("""INSERT INTO observed_runs (run_id, label, created_ms, from_ms, to_ms, data)
                VALUES (%(id)s, %(label)s, %(created_ms)s, %(from_ms)s, %(to_ms)s, %(data)s::jsonb)
                ON CONFLICT (run_id) DO NOTHING""", {**meta, "data": json_bytes(document).decode()})

    def runs(self):
        from psycopg.rows import dict_row
        with self.connect() as db, db.cursor(row_factory=dict_row) as cursor:
            cursor.execute("""SELECT run_id as id, label, created_ms, from_ms, to_ms,
                data #>> '{job,config,profile}' AS profile FROM observed_runs
                ORDER BY created_ms DESC, id DESC LIMIT %s""", (MAX_RUNS,))
            return cursor.fetchall()


class ClickHouse:
    name = "clickhouse"

    def __init__(self, uri):
        self.uri = uri.rstrip("/") + "/"
        self.password = os.environ["OBS_CLICKHOUSE_PASSWORD"]
        self.query("""CREATE TABLE IF NOT EXISTS observed_runs (
            run_id String, label String, created_ms UInt64, from_ms UInt64, to_ms UInt64, data String
            ) ENGINE MergeTree ORDER BY run_id""")

    def query(self, query, *, params=None, data=b""):
        args = {"database": "observatory", "query": query, "output_format_json_quote_64bit_integers": "0",
                **(params or {})}
        request = Request(self.uri + "?" + urlencode(args), data=data,
                          headers={"X-ClickHouse-User": "observatory", "X-ClickHouse-Key": self.password})
        with urlopen(request, timeout=8) as response:
            result = response.read(HISTORY_LIMIT * 2 + 1)
        if len(result) > HISTORY_LIMIT * 2:
            raise RuntimeError("Database response exceeded the prototype limit")
        return result

    def get(self, run_id):
        result = self.query("""SELECT data FROM observed_runs WHERE run_id = {run_id:String}
            LIMIT 1 FORMAT JSONEachRow""", params={"param_run_id": run_id})
        return json.loads(json.loads(result)["data"]) if result else None

    def put(self, meta, document):
        row = {key: value for key, value in meta.items() if key != "profile"}
        row.update(run_id=meta["id"], data=json_bytes(document).decode())
        del row["id"]
        self.query("INSERT INTO observed_runs FORMAT JSONEachRow", data=json_bytes(row) + b"\n")

    def runs(self):
        result = self.query(f"""SELECT run_id as id, any(label) as label, any(created_ms) as created_ms,
            any(from_ms) as from_ms, any(to_ms) as to_ms,
            any(JSONExtractString(data, 'job', 'config', 'profile')) as profile FROM observed_runs GROUP BY run_id
            ORDER BY created_ms DESC, id DESC LIMIT {MAX_RUNS} FORMAT JSONEachRow""")
        return [json.loads(line) for line in result.splitlines()]


def connect():
    backend = os.environ["OBS_BACKEND"]
    return {"postgres": Postgres, "clickhouse": ClickHouse}[backend](os.environ["OBS_DATABASE"])


def put_verified(store, document):
    meta = metadata(validate_run(document))
    existing = store.get(meta["id"])
    if existing is None:
        store.put(meta, document)
        existing = store.get(meta["id"])
    if existing != document:
        raise ValueError("Run ID already refers to different immutable evidence")
    return meta
