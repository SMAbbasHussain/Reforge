"""Re-run discovery, grant approvals, approve current blueprint, start a build."""

import json
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"


def main() -> None:
    pid = sys.argv[1]
    c = httpx.Client()
    r = c.post(
        BASE + "/api/auth/login",
        json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
    )
    r.raise_for_status()

    p = c.get(f"{BASE}/api/projects/{pid}").json()
    bpv = p["current_blueprint_version_id"]
    print("blueprint:", bpv)

    t0 = time.time()
    d = c.post(f"{BASE}/api/blueprints/{bpv}/discovery", json={"max_candidates_per_module": 5}, timeout=900)
    print(f"discovery: {d.status_code} in {time.time() - t0:.0f}s")
    if d.status_code >= 500:
        print(d.text[:500])
        raise SystemExit(1)
    for mid, s in (d.json().get("selection") or {}).items():
        repo = s.get("selected_repository") or s.get("repository") or s.get("repository_url")
        print(f"  {mid:22s} score={s.get('score')} repo={repo} approval={s.get('requires_approval')}")

    for a in c.get(f"{BASE}/api/projects/{pid}/approvals").json():
        if a.get("status") == "pending":
            r = c.post(f"{BASE}/api/approvals/{a['id']}/decision", json={"decision": "granted", "comment": "e2e"})
            print("granted", a.get("approval_type"), r.status_code)

    versions = c.get(f"{BASE}/api/projects/{pid}/blueprints").json()
    current = versions[0]
    if current["id"] != bpv:
        r = c.post(f"{BASE}/api/blueprints/{current['id']}/approve", json={"decision": "granted", "comment": "e2e post-discovery"})
        print("approved new version:", current["id"], r.status_code)
        bpv = current["id"]

    b = c.post(f"{BASE}/api/projects/{pid}/builds", json={"auto_start": True})
    print("build:", b.status_code)
    print(b.text[:200])


if __name__ == "__main__":
    main()
