#!/usr/bin/env python3
"""Prints one line per new unresolved Claude Bridge incident, for the Monitor tool."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402


def scan(seen, out):
    for p in server.incident_files():
        if p in seen:
            continue
        try:
            d = server.load(p)
        except (ValueError, OSError):
            continue
        seen.add(p)
        if d.get("resolved"):
            continue
        summary = (d.get("summary") or "").replace("\n", " ")[:200]
        out.write("INCIDENT %s %s %s %s\n" % (d.get("script"), p, d.get("trigger"), summary))
        out.flush()


def main(interval=2.0):
    sys.stdout.reconfigure(encoding="utf-8")
    print("watching " + str(server.root()), flush=True)
    seen = set()
    while True:
        scan(seen, sys.stdout)
        time.sleep(interval)


if __name__ == "__main__":
    main()
