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
st = (b.get("stages") or {}).get("product_verification") or {}
d = st.get("detail") or {}
print("satisfied:", d.get("satisfied"), "| auto_repaired:", d.get("auto_repaired"))
print("alignment:", d.get("alignment_score"))
print("repair_summary:", d.get("repair_summary"))
print("summary:", str(d.get("summary"))[:400])
print("mismatches:", json.dumps(d.get("mismatches"))[:600])
