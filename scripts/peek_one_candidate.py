import httpx

c = httpx.Client()
r = c.post(
    "http://127.0.0.1:8000/api/auth/login",
    json={"email": "e2e@reforgetest.dev", "password": "reforge-e2e-pass-1"},
)
r.raise_for_status()
e = c.get("http://127.0.0.1:8000/api/projects/prj_204af994cbe74d65a098ba5169ed73a4/candidates").json()
print("count:", len(e))
print("keys:", sorted(e[0]) if e else None)
print("first row:", {k: e[0][k] for k in list(e[0])[:12]} if e else None)
