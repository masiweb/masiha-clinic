"""Disable external HTTP(S) transports for staged synthetic fixtures."""
import os

def seal():
    # The spawned parallel fixture uses an explicit loopback Chrome mapping.
    # Driver API requests must never resolve to the real synthetic URL host.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ[name] = "http://127.0.0.1:1"
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
