#!/usr/bin/env python3
"""A fake `gh` for the worker-contract test. Reads routes from $FAKE_GH_ROUTES (JSON), logs
every argv line to $FAKE_GH_LOG and refuses every write (exit 1)."""
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
if args[:1] == ["--version"]:
    print("gh version 0.0.0 (fake)")
    sys.exit(0)
if args[:2] == ["auth", "status"]:
    print("Logged in (fake)")
    sys.exit(0)
if args[:1] != ["api"] or "-X" in args or "--input" in args or "--method" in args or "graphql" in args:
    print("fake gh: writes are refused in tests", file=sys.stderr)
    sys.exit(1)
include = "-i" in args
path = next(a for i, a in enumerate(args[1:], 1) if not a.startswith("-") and args[i - 1] != "-H")
if os.environ.get("FAKE_GH_SLOW") and path == "rate_limit":
    import time
    time.sleep(float(os.environ["FAKE_GH_SLOW"]))  # a slow first read
routes = json.load(open(os.environ["FAKE_GH_ROUTES"]))
if path in routes:
    head = "HTTP/2.0 200 OK\r\nX-Ratelimit-Remaining: 4999\r\nX-Ratelimit-Limit: 5000\r\n\r\n" if include else ""
    print(head + json.dumps(routes[path]))
    sys.exit(0)
print(f"fake gh: no route for {path}", file=sys.stderr)
sys.exit(1)
