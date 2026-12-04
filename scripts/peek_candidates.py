import json

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
pid = "prj_204af994cbe74d65a098ba5169ed73a4"
evals = c.get(f"http://127.0.0.1:8000/api/projects/{pid}/candidates").json()
seen = set()
for e in evals:
    if e.get("rank") != 1 or e["module_id"] in seen:
        continue
    seen.add(e["module_id"])
    ev = e.get("evidence") or {}
    print(
        f"{e['module_id']:22s} rank1 url={ev.get('url')} "
        f"stars={(e.get('scores') or {}).get('stars', ev.get('stars'))} "
        f"total={(e.get('scores') or {}).get('total')}"
    )
