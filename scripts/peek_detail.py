import json

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
b = c.get("http://127.0.0.1:8000/api/builds/bld_c08278bcea0947c4bd48e6cc1546ada2").json()
stages = b.get("stages") or {}

for name in ("product_verification", "end_to_end_validation", "module_integration", "candidate_selection", "repository_acquisition"):
    st = stages.get(name) or {}
    print(f"=== {name} ===")
    print(json.dumps(st.get("detail") or {}, indent=2)[:1800])
    print()
