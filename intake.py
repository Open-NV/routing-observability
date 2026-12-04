"""Read final reviewer outputs from the coordinator's trusted local Codex sessions."""
import argparse
import json
import uuid
from pathlib import Path
from publisher import REPO, digest, require

PATHS = {"open-source-hygiene": "/root/hygiene", "security": "/root/security", "technical": "/root/technical"}


def load_session(root, parent, role, session):
    session = str(uuid.UUID(session))
    paths = list(root.glob(f"*/*/*/*-{session}.jsonl"))
    require(len(paths) == 1, "Session must resolve uniquely")
    last = None
    with paths[0].open() as stream:
        meta = json.loads(next(stream))["payload"]
        origin = meta["source"]["subagent"]["thread_spawn"]
        require(meta["id"] == session and origin["parent_thread_id"] == parent and
                origin["agent_path"] == PATHS[role], "Unexpected reviewer identity")
        for line in stream:
            event = json.loads(line)
            if event["type"] == "event_msg":
                payload = event["payload"]
                if payload["type"] in ("task_started", "turn_aborted"):
                    last = None
                elif payload["type"] == "task_complete":
                    last = payload["last_agent_message"]
    require(last is not None, "No completed final verdict")
    receipt = json.loads(last)
    require(receipt["role"] == role and receipt["repository"] == REPO, "Unexpected verdict origin")
    return {"session": session, "receipt": receipt, "digest": digest(receipt)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path, help="trusted coordinator request metadata")
    parser.add_argument("parent", type=uuid.UUID)
    for role in PATHS:
        parser.add_argument(role)
    args = vars(parser.parse_args())
    batch = json.loads(args["request"].read_text())
    root = Path.home() / ".codex" / "sessions"
    batch["reviews"] = [load_session(root, str(args["parent"]), role, args[role]) for role in PATHS]
    print(json.dumps(batch, ensure_ascii=False))
