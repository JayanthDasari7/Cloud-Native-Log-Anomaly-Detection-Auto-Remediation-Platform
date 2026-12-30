"""Small steady workload for the Phase 2 demo, also usable without Docker."""

import os
import time
from urllib.request import urlopen


def main():
    url = os.getenv("APP_URL", "http://127.0.0.1:8100").rstrip("/") + "/work"
    interval = float(os.getenv("PROBE_INTERVAL_SECONDS", "2"))
    if not 1 <= interval <= 300:
        raise ValueError("PROBE_INTERVAL_SECONDS must be 1–300")
    while True:
        start = time.monotonic()
        try:
            with urlopen(url, timeout=5) as response:
                response.read()
        except OSError as exc:
            print(f"Probe failed: {exc}", flush=True)
        time.sleep(max(0.1, interval - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
