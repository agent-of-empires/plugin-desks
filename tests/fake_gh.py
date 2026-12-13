#!/usr/bin/env python3
"""A fake `gh` for the worker-contract test. Reads routes from $FAKE_GH_ROUTES (JSON),
logs every argv line to $FAKE_GH_LOG, refuses every write (exit 1) and answers GraphQL
with an error."""
import json
import os
import re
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
if args[:3] == ["api", "-i", "graphql"]:
    # a read, never a write; this fake answers no GraphQL, so the worker reads over REST
    print('HTTP/2.0 200 OK\r\n\r\n{"data": null, "errors": [{"message": "fake gh: no GraphQL"}]}')
    sys.exit(0)
if args[:1] != ["api"] or "-X" in args or "--input" in args or "--method" in args:
    print("fake gh: writes are refused in tests", file=sys.stderr)
    sys.exit(1)
include = "-i" in args
path = next(a for i, a in enumerate(args[1:], 1) if not a.startswith("-") and args[i - 1] != "-H")
base, _, q = path.partition("?")
page = int((re.search(r"(?:^|&)page=(\d+)", q) or [0, 1])[1])
parts = sorted(p for p in q.split("&") if p and not re.match(r"(per_page|page|sort|direction)=", p))
key = base + ("?" + "&".join(parts) if parts else "")
if os.environ.get("FAKE_GH_SLOW_PULLS") and base.endswith("/pulls"):
    import time
    time.sleep(float(os.environ["FAKE_GH_SLOW_PULLS"]))  # a slow first read
routes = json.load(open(os.environ["FAKE_GH_ROUTES"]))
if key in routes:
    v = routes[key]
    body = json.dumps([] if page > 1 and isinstance(v, list) else v)
elif base.endswith(("/check-runs", "/status")) or "/actions/runs" in base:
    body = "{}"
elif base.endswith(("/reviews", "/comments", "/files", "/commits", "/members", "/pulls", "/issues")):
    body = "[]"
else:
    body = None
if body is not None:
    print(("HTTP/2.0 200 OK\r\nX-Ratelimit-Remaining: 4999\r\nX-Ratelimit-Limit: 5000\r\n\r\n" if include else "") + body)
    sys.exit(0)
print(f"fake gh: no route for {key}", file=sys.stderr)
sys.exit(1)
