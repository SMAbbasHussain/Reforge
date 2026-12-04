import json
import sys

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
bid = sys.argv[1]
arts = c.get(f"http://127.0.0.1:8000/api/builds/{bid}/artifacts").json()
for a in arts:
    print(a.get("kind"), "|", str(a.get("data"))[:120].replace("\n", " "))
