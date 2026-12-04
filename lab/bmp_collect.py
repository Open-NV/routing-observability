"""Receive one BMP connection from the pinned lab observer."""
import socket
import sys
from pathlib import Path

LIMIT = 8 * 1024 * 1024
directory = Path("/capture")
with socket.socket() as listener:
    listener.settimeout(120)
    listener.bind(("0.0.0.0", 11019))
    listener.listen(1)
    (directory / "ready").touch()
    stream, source = listener.accept()
    with stream, (directory / "stream.bmp").open("xb", buffering=0) as capture:
        if source[0] != sys.argv[1]:
            raise RuntimeError("Unexpected BMP exporter")
        stream.settimeout(120)
        size = 0
        while data := stream.recv(65536):
            size += len(data)
            if size > LIMIT:
                raise RuntimeError("BMP capture exceeds 8 MiB")
            capture.write(data)
    raise RuntimeError("BMP exporter disconnected")
