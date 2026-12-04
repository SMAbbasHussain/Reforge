import json
import sys

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
b = c.get(f"http://127.0.0.1:8000/api/builds/{sys.argv[1]}").json()
stages = b.get("stages") or {}
for name in ("candidate_selection", "repository_acquisition", "module_integration", "dependency_resolution"):
    st = stages.get(name) or {}
    print(f"=== {name} ===")
    print(json.dumps(st.get("detail") or {}, indent=2)[:1400])
    print()
