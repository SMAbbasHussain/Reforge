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
b = c.get(f"http://127.0.0.1:8000/api/builds/{bid}").json()
m = b.get("metrics") or {}
print("status:", b["status"])
print("alignment:", m.get("product_alignment_score"), "satisfied:", m.get("product_alignment_satisfied"))

arts = c.get(f"http://127.0.0.1:8000/api/builds/{bid}/artifacts").json()
for a in arts:
    if a.get("kind") == "product-verification":
        d = a.get("data") or {}
        print("summary:", str(d.get("summary"))[:500])
        print("mismatches:", d.get("mismatches"))
    if a.get("kind") == "build-manifest":
        data = a.get("data") or {}
        files = data.get("files") or data.get("entries") or []
        names = [f if isinstance(f, str) else f.get("path") for f in files][:20]
        print("manifest files:", names)
