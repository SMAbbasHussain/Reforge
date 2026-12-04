import json

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
pid = "prj_204af994cbe74d65a098ba5169ed73a4"
b = c.get("http://127.0.0.1:8000/api/builds/bld_c08278bcea0947c4bd48e6cc1546ada2").json()
st = (b.get("stages") or {}).get("candidate_discovery") or {}
print("=== candidate_discovery detail ===")
print(json.dumps(st.get("detail") or {}, indent=2)[:2500])

arts = c.get(f"http://127.0.0.1:8000/api/projects/{pid}/artifacts").json()
for a in arts:
    if a.get("kind") in ("discovery-summary", "candidate-selection", "selection"):
        print("=== artifact", a["kind"], "===")
        print(json.dumps(a.get("data") or {}, indent=2)[:2500])
