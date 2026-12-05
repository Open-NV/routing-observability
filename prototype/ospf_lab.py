"""Drive synthetic OSPF churn and read the lab observer's LSDB and SPF results."""
import json
import subprocess
import time

from lab import run as lab
from routing_replay.format import require

from .ospf import AREAS, OBSERVER, PHASES, summarize, verify_sample

LINKS = {"obs": (("eth1", "0.0.0.0"), ("eth2", "0.0.0.1")),
         "a": (("eth1", "0.0.0.0"),), "b": (("eth1", "0.0.0.1"),)}
ROUTERS = {"obs": OBSERVER, **{node: router for node, router, _ in AREAS.values()}}


def configure(work):
    daemons = work / "configs/daemons"
    daemons.write_text(daemons.read_text().replace("bgpd=yes", "bgpd=no") +
                       'ospfd=yes\nospfd_options="-A 127.0.0.1"\n')
    for node, interfaces in LINKS.items():
        lines = [f"hostname {node}", "router ospf", f" ospf router-id {ROUTERS[node]}", "exit"]
        for interface, area in interfaces:
            lines.extend((f"interface {interface}", f" ip ospf area {area}", " ip ospf network point-to-point",
                          " ip ospf hello-interval 1", " ip ospf dead-interval 4", "exit"))
        (work / "configs" / f"{node}.conf").write_text("\n".join(lines) + "\n")


def advertise(area, enabled):
    node, _, prefix = AREAS[area]
    if enabled:
        lab.run(["docker", "exec", "clab-churn-" + node, "ip", "addr", "add", prefix, "dev", "lo"])
        lab.vty(node, "configure terminal", "interface lo", "ip ospf passive", f"ip ospf area {area}")
    else:
        lab.run(["docker", "exec", "clab-churn-" + node, "ip", "addr", "del", prefix, "dev", "lo"])


def checkpoint(phase, expected):
    deadline = time.monotonic() + 45
    observed = "no observer response"
    while time.monotonic() < deadline:
        try:
            sample = {"phase": phase,
                      "lsdb": json.loads(lab.vty("obs", "show ip ospf database router json", deadline=deadline)),
                      "neighbors": json.loads(lab.vty("obs", "show ip ospf neighbor json", deadline=deadline)),
                      "routes": json.loads(lab.vty("obs", "show ip ospf route json", deadline=deadline)),
                      "at_ms": time.time_ns() // 1_000_000}
            rows = verify_sample(sample, expected)
            for area, (_, peer, _) in AREAS.items():
                require(peer in rows[area][OBSERVER]["link_labels"] and
                        OBSERVER in rows[area][peer]["link_labels"],
                        f"Awaiting reciprocal Router-LSA links in area {area}")
            return sample
        except (ValueError, KeyError, subprocess.SubprocessError) as error:
            observed = str(error)
        time.sleep(0.5)
    raise RuntimeError(f"OSPF checkpoint {phase} did not converge: {observed}")


def capture(job):
    samples = []
    previous = frozenset()
    for phase, current in PHASES.items():
        for area in sorted(previous ^ current):
            time.sleep(job["config"]["pace"])
            advertise(area, area in current)
        samples.append(checkpoint(phase, current))
        previous = current
    return {"job": job, "samples": samples, "report": summarize(samples)}
