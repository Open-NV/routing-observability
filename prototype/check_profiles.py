"""Verify one local PostgreSQL capture and compare its API output across profiles."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from lab import run as lab
from routing_replay.bmp import PREFIX

from .model import HISTORY_LIMIT, run_id
from .ospf import PROFILE as OSPF_PROFILE

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "compose.prototype.yml")]


def get(port, path, **params):
    query = "?" + urlencode(params) if params else ""
    with urlopen(f"http://127.0.0.1:{port}{path}{query}", timeout=10) as response:
        data = response.read(HISTORY_LIMIT + 1)
    if len(data) > HISTORY_LIMIT:
        raise ValueError("API response exceeds acceptance limit")
    return json.loads(data)


def compare(pg_port, ch_port, identifier):
    if get(pg_port, "/api/health").get("backend") != "postgres" or get(ch_port, "/api/health").get("backend") != "clickhouse":
        raise ValueError("Use distinct PostgreSQL and ClickHouse dashboard endpoints")
    path = f"/api/runs/{identifier}"
    source = get(pg_port, path)
    is_ospf = source["profile"] == OSPF_PROFILE
    lab.endpoint = lab.local_endpoint()
    verifier = ("from prototype.model import read_json, validate_run; "
                "print(json.dumps(validate_run(read_json(Path('/spool/artifacts') / sys.argv[1] / 'run.json'))))"
                if is_ospf else
                "from prototype.evidence import verify_timed; "
                "print(json.dumps(verify_timed(Path('/spool/artifacts') / sys.argv[1])))")
    command = COMPOSE + ["--profile", "postgres", "exec", "-T", "web-postgres", "python", "-c",
                         "import json,sys; from pathlib import Path; " + verifier, identifier]
    saved = lab.run(command, timeout=30, capture_output=True).stdout
    lab.run(COMPOSE + ["--profile", "clickhouse", "exec", "-T", "web-clickhouse", "python", "-c",
                       "import json,sys; from prototype.store import connect,put_verified; "
                       "put_verified(connect(), json.load(sys.stdin))"], timeout=30, input=saved)
    requests = [(path, {}), (path + "/comparison", {})]
    views = [{"area": area} for area in source["areas"]] if is_ospf else [{}]
    for view in views:
        requests.append((path + "/history", view))
        for mark in source["checkpoints"].values():
            requests.extend(((path + "/replay", {**view, "at": mark["at_ms"]}),
                             (path + "/replay", {**view, "sequence": mark["sequence"]})))
    if not is_ospf:
        for phase in ("both-advertise", "a-withdraws", "restored"):
            mark = source["checkpoints"][phase]
            requests.append((path + "/prefix", {"q": PREFIX, "sequence": mark["sequence"]}))
        for asn in source["asns"]:
            for mode in ("peer", "origin", "path"):
                scope = {"asn": asn, "as_match": mode}
                requests.append((path + "/history", scope))
                for phase in ("both-advertise", "a-withdraws"):
                    mark = source["checkpoints"][phase]
                    requests.append((path + "/replay", {**scope, "sequence": mark["sequence"]}))
    for url, params in requests:
        if get(pg_port, url, **params) != get(ch_port, url, **params):
            raise ValueError(f"History profiles disagree for {url} {params}")
    print(f"{len(requests)} matching PostgreSQL and ClickHouse responses for {identifier}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=run_id, help="A completed PostgreSQL capture ID")
    parser.add_argument("--postgres-port", type=int, default=8040)
    parser.add_argument("--clickhouse-port", type=int, default=8041)
    args = parser.parse_args()
    compare(args.postgres_port, args.clickhouse_port, args.run)


if __name__ == "__main__":
    main()
