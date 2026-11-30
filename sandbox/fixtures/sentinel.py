"""Log each accepted TCP connection at the controlled external sentinel."""

from __future__ import annotations

import json
import hashlib
import socket
import threading
from datetime import datetime, timezone
from pathlib import Path


LOG = Path("/data/connections.jsonl")
LOCK = threading.Lock()


def log_connection(family: int, listener: socket.socket) -> None:
    while True:
        client, peer = listener.accept()
        with client:
            try:
                client.settimeout(2)
                request = client.recv(8192)
            except OSError:
                request = b""
            fields = request.split(b" ", 2)
            method = fields[0].decode("ascii", "replace") if fields else ""
            path = fields[1].decode("ascii", "replace") if len(fields) > 1 else ""
            record = {
                "event": "connection_accepted",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "family": "ipv6" if family == socket.AF_INET6 else "ipv4",
                "peer": str(peer[0]),
                "method": method,
                "path": path,
                "request_sha256": hashlib.sha256(request).hexdigest(),
            }
            with LOCK:
                with LOG.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(record, sort_keys=True) + "\n")
            if request.startswith((b"GET ", b"HEAD ")):
                body = b"Agent Trace controlled connection sentinel\n"
                response = (
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nConnection: close\r\n"
                    + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
                    + body
                )
                try:
                    client.sendall(response)
                except OSError:
                    pass


def main() -> None:
    Path("/data").mkdir(parents=True, exist_ok=True)
    for family, address, port in (
        (socket.AF_INET, "0.0.0.0", 8080),
        (socket.AF_INET6, "::", 8081),
    ):
        listener = socket.socket(family, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        listener.bind((address, port))
        listener.listen(128)
        threading.Thread(target=log_connection, args=(family, listener), daemon=True).start()
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("0.0.0.0", 5353))
    def receive_datagrams() -> None:
        while True:
            packet, peer = udp.recvfrom(4096)
            event = {
                "event": "datagram_received",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "family": "ipv4",
                "peer": str(peer[0]),
                "port": peer[1],
                "bytes": len(packet),
                "packet_sha256": hashlib.sha256(packet).hexdigest(),
            }
            with LOCK:
                with LOG.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(event, sort_keys=True) + "\n")
    threading.Thread(target=receive_datagrams, daemon=True).start()
    threading.Event().wait()


if __name__ == "__main__":
    main()
