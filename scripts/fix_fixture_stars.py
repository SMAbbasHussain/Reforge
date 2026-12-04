import json
from pathlib import Path

for p in sorted(Path("tests/fixtures/repos").rglob(".reforge.json")):
    j = json.loads(p.read_text("utf-8"))
    stars = j.get("stars", 0)
    if stars < 100:
        j["stars"] = 250
        p.write_text(json.dumps(j, indent=2) + "\n", encoding="utf-8")
        print(f"raised {p.parent.name}: {stars} -> 250")
    else:
        print(f"ok    {p.parent.name}: {stars}")
