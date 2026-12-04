import sys

import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
b = c.get(f"http://127.0.0.1:8000/api/builds/{sys.argv[1] if len(sys.argv) > 1 else 'bld_c08278bcea0947c4bd48e6cc1546ada2'}").json()
stages = b.get("stages") or {}
print("status:", b["status"], "| stage:", b.get("current_stage"))
for name in sorted(stages, key=lambda s: stages[s].get("started_at") or "9999"):
    st = stages[name]
    err = f" ERROR={str(st.get('error'))[:200]}" if st.get("error") else ""
    print(f"  {name:28s} {st.get('status'):10s} attempts={st.get('attempts')}{err}")
m = b.get("metrics") or {}
print("metrics:", {k: m.get(k) for k in ("product_alignment_satisfied", "product_alignment_score", "product_auto_repaired", "total_duration_ms")})
