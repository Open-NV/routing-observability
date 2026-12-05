"""Receive one bounded BMP connection from the pinned lab observer."""
import json
from pathlib import Path
import signal
import socket
import struct
import sys
import time

LIMIT = 8 * 1024 * 1024
DIRECTORY = Path("/capture")
stop = False


def request_disconnect(_signal, _frame):
    global stop
    stop = True


def capture(stream, output, timing, interrupt_dump):
    size = 0
    reads = 0
    deadline = time.monotonic() + 120
    remaining = 0
    header = bytearray()
    kind = None
    stream.settimeout(0.25)
    while not stop and time.monotonic() < deadline:
        if interrupt_dump:
            count = remaining or 6 - len(header)
        else:
            count = 65536
        try:
            data = stream.recv(count)
        except socket.timeout:
            continue
        if not data:
            raise RuntimeError("BMP exporter disconnected unexpectedly")
        size += len(data)
        if size > LIMIT:
            raise RuntimeError("BMP capture exceeds 8 MiB")
        reads += 1
        if reads > 8192:
            raise RuntimeError("BMP capture exceeds receive-fragment limit")
        output.write(data)
        timing.write(f"{size} {time.time_ns()}\n".encode())
        if not interrupt_dump:
            continue
        # Read exactly to the first Route Monitoring frame, then close TCP.
        # An EOR or any other unexpected first route frame fails verification.
        if remaining:
            remaining -= len(data)
            if remaining:
                continue
        else:
            header.extend(data)
            if len(header) < 6:
                continue
            version, length, kind = struct.unpack("!BIB", header)
            if version != 3 or not 6 <= length <= 65535:
                raise RuntimeError("Invalid BMP frame during interrupted capture")
            remaining = length - 6
            if remaining:
                continue
        if kind == 0:
            return "first-route-frame", size
        header.clear()
    if stop and not interrupt_dump:
        return "requested-disconnect", size
    raise RuntimeError("BMP capture timed out or was interrupted unexpectedly")


def main():
    signal.signal(signal.SIGUSR1, request_disconnect)
    with socket.socket() as listener:
        listener.settimeout(120)
        listener.bind(("0.0.0.0", 11019))
        listener.listen(1)
        (DIRECTORY / "ready").touch()
        stream, source = listener.accept()
        with (stream, (DIRECTORY / "stream.bmp").open("xb", buffering=0) as output,
              (DIRECTORY / "timing.tsv").open("xb", buffering=0) as timing):
            if source[0] != sys.argv[1]:
                raise RuntimeError("Unexpected BMP exporter")
            reason, size = capture(stream, output, timing, sys.argv[2:] == ["interrupt-dump"])
    marker = DIRECTORY / "closed.tmp"
    marker.write_text(json.dumps({"reason": reason, "bytes": size}) + "\n")
    marker.rename(DIRECTORY / "closed.json")
    while True:
        signal.pause()  # Leave closed evidence readable until lab teardown.


if __name__ == "__main__":
    main()
