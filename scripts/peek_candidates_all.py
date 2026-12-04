import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
pid = "prj_204af994cbe74d65a098ba5169ed73a4"
evals = c.get(f"http://127.0.0.1:8000/api/projects/{pid}/candidates").json()
versions = {e.get("blueprint_version_id") for e in evals}
print("versions present:", versions)
target = versions and max(versions)
print("showing latest version:", target)
by_mod: dict[str, list] = {}
for e in evals:
    if e.get("blueprint_version_id") != target:
        continue
    by_mod.setdefault(e["module_id"], []).append(e)
for mid, rows in sorted(by_mod.items()):
    print(f"== {mid} ({len(rows)} rows)")
    for e in rows[:3]:
        ev = e.get("evidence") or {}
        sc = e.get("scores") or {}
        print(
            f"   rank={e.get('rank')} decision={e.get('decision'):14s} "
            f"url={ev.get('url')} total={sc.get('total')}"
        )
