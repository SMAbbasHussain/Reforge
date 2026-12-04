"""Monitor a build: poll status, print per-stage status + detail, exit on completion.

Usage: uv run python scripts/e2e_monitor.py <build_id> [--interval 20]
"""

from __future__ import annotations

import json
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"
EMAIL = "e2e@reforgetest.dev"
PASSWORD = "reforge-e2e-pass-1"

TERMINAL = {"succeeded", "failed", "cancelled"}


def main() -> None:
    build_id = sys.argv[1]
    interval = 20
    if "--interval" in sys.argv:
        interval = int(sys.argv[sys.argv.index("--interval") + 1])

    with httpx.Client() as client:
        r = client.post(BASE + "/api/auth/login", json={"email": EMAIL, "password": PASSWORD}, timeout=30)
        r.raise_for_status()

        last_snapshot: str = ""
        while True:
            b = client.get(f"{BASE}/api/builds/{build_id}", timeout=60).json()
            status = b.get("status")
            stages = b.get("stages") or {}
            lines = []
            for name in sorted(stages, key=lambda s: stages[s].get("started_at") or "9999"):
                st = stages[name]
                detail = st.get("detail") or {}
                brief = ""
                if detail:
                    keys = [k for k in detail if detail[k]]
                    brief = " | " + ", ".join(f"{k}={json.dumps(detail[k])[:80]}" for k in keys[:4])
                err = f" ERROR={str(st.get('error'))[:120]}" if st.get("error") else ""
                lines.append(f"  {name:28s} {st.get('status'):12s} attempts={st.get('attempts')}{err}{brief}")
            snapshot = f"status={status}\n" + "\n".join(lines)
            if snapshot != last_snapshot:
                print(f"--- {time.strftime('%H:%M:%S')} ---")
                print(snapshot)
                last_snapshot = snapshot
            if status in TERMINAL:
                print(f"\nBUILD {status}")
                print("metrics:", json.dumps(b.get("metrics") or {}, indent=2)[:3000])
                return
            time.sleep(interval)


if __name__ == "__main__":
    main()
