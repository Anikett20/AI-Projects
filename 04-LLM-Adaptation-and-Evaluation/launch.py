"""Start only on IPv4 loopback. Reuse a running Relay instance without terminating anything."""

import argparse
import json
import socket
import threading
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8770"


def ready():
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            URL + "/health", timeout=1
        ) as r:
            return json.load(r).get("service") == "relay-04"
    except (OSError, ValueError, AttributeError):
        return False


def show():
    for _ in range(90):
        if ready():
            webbrowser.open(URL)
            return
        time.sleep(1)


def main():
    args = argparse.ArgumentParser(description="Open the Relay lab on localhost")
    args.add_argument("--no-browser", action="store_true")
    cli = args.parse_args()
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8770))
        except OSError:
            if not ready():
                raise SystemExit(
                    "Port 8770 is occupied by another service. Nothing was stopped."
                )
            print("Relay is already running at", URL)
            if not cli.no_browser:
                webbrowser.open(URL)
            return
    print("Loading Relay on", URL, "(Ctrl+C to stop)", flush=True)
    if not cli.no_browser:
        threading.Thread(target=show, daemon=True).start()
    import uvicorn

    uvicorn.run(
        "lab.server:app",
        host="127.0.0.1",
        port=8770,
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
