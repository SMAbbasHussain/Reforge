import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
b = c.get("http://127.0.0.1:8000/api/builds/bld_c08278bcea0947c4bd48e6cc1546ada2").json()
print("status:", b["status"], "| stage:", b.get("current_stage"))
for name in sorted(b.get("stages") or {}):
    st = b["stages"][name]
    detail = st.get("detail") or {}
    brief = ""
    if detail:
        brief = " | " + ", ".join(f"{k}" for k in list(detail)[:5])
    err = f" ERROR={str(st.get('error'))[:150]}" if st.get("error") else ""
    print(f"  {name:30s} {st.get('status'):10s} attempts={st.get('attempts')}{err}{brief}")
