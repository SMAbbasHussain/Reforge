import json

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
p = c.get("http://127.0.0.1:8000/api/projects/prj_204af994cbe74d65a098ba5169ed73a4").json()
print("project.target_chassis:", json.dumps(p.get("target_chassis"), indent=2))
v = c.get(f"http://127.0.0.1:8000/api/blueprints/{p['current_blueprint_version_id']}").json()
doc = v.get("document") or {}
print("blueprint target_chassis:", json.dumps(doc.get("target_chassis"), indent=2))
print("architecture.stack:", json.dumps((doc.get("architecture") or {}).get("stack"), indent=2))
