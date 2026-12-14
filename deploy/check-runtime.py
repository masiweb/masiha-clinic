#!/usr/bin/env python3
"""Check the real installed browser without visiting Boghrat or reading records."""
import base64
import hashlib
import http.client
import json
import os
import socket
import subprocess
import time
from urllib.parse import urlparse


def check_ports():
    raw = subprocess.check_output(["ss", "-H", "-ltn"], text=True)
    for port in (5900, 6080, 9222):
        addresses = [line.split()[3] for line in raw.splitlines()
                     if line.split()[3].endswith(":" + str(port))]
        if not addresses or any(a not in (f"127.0.0.1:{port}", f"[::1]:{port}") for a in addresses):
            raise RuntimeError(f"Port {port} is absent or not loopback-only")


def check_cdp():
    connection = http.client.HTTPConnection("127.0.0.1", 9222, timeout=3)
    try:
        connection.request("GET", "/json/version")
        response = connection.getresponse()
        data = json.loads(response.read())
        url = urlparse(data.get("webSocketDebuggerUrl", ""))
        if response.status != 200 or url.hostname != "127.0.0.1" or url.port != 9222:
            raise RuntimeError("Invalid CDP endpoint")
    finally:
        connection.close()


def check_vnc():
    with socket.create_connection(("127.0.0.1", 5900), timeout=3) as sock:
        if not sock.recv(12).startswith(b"RFB "):
            raise RuntimeError("VNC handshake failed")


def check_websockify():
    key = base64.b64encode(os.urandom(16)).decode()
    expected = base64.b64encode(hashlib.sha1(
        (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
    ).digest()).decode()
    connection = http.client.HTTPConnection("127.0.0.1", 6080, timeout=3)
    try:
        connection.request("GET", "/websockify", headers={
            "Upgrade": "websocket", "Connection": "Upgrade",
            "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": key,
            "Sec-WebSocket-Protocol": "binary",
        })
        response = connection.getresponse()
        if response.status != 101 or response.getheader("Sec-WebSocket-Accept") != expected:
            raise RuntimeError("WebSocket handshake failed")
    finally:
        connection.close()


def main():
    deadline = time.monotonic() + 90
    while True:
        try:
            check_ports()
            check_cdp()
            check_vnc()
            check_websockify()
            break
        except (OSError, ValueError, RuntimeError, http.client.HTTPException):
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)
    print("PASS: loopback-only CDP, VNC and WebSocket handshakes")


if __name__ == "__main__":
    main()
