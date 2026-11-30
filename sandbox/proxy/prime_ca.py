"""Trigger mitmproxy's per-run CA creation without issuing a registry request."""

from __future__ import annotations

import socket
import ssl


sock = socket.create_connection(("127.0.0.1", 8080), timeout=5)
sock.sendall(b"CONNECT clean-index.fixture.test:443 HTTP/1.1\r\nHost: clean-index.fixture.test:443\r\n\r\n")
response = b""
while b"\r\n\r\n" not in response:
    response += sock.recv(4096)
if b"200" not in response.split(b"\r\n", 1)[0]:
    raise SystemExit(f"mitmproxy CONNECT failed: {response!r}")
context = ssl._create_unverified_context()
tls = context.wrap_socket(sock, server_hostname="clean-index.fixture.test")
tls.do_handshake()
tls.close()
