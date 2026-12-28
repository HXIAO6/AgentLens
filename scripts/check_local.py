"""通过真实本地模型测试同一批任务。用内存外的临时库，不修改用户数据。"""

import os, sys, time, json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
os.environ["AGENTLENS_DB"] = (
    f"sqlite:///{root / '.cache' / ('probe' + str(time.time_ns()) + '.db')}"
)
from backend.main import app
from fastapi.testclient import TestClient

cases = [
    ("请用工具计算 (127+38)*26，只回答数值", "calculate", "4290"),
    ("请用工具求 17、2、91、4、8 的中位数，只输出数字", "median", "8"),
    (
        "请用工具计算 2026-12-29 之后 8 天的日期，结果格式为 YYYY-MM-DD",
        "date_add",
        "2027-01-06",
    ),
]
if __name__ == "__main__":
    results = []
    with TestClient(app, headers={"x-agentlens": "1"}) as c:
        for m in c.get("/api/ollama").json()["models"]:
            if not m["name"].startswith("qwen"):
                continue
            a = c.post(
                "/api/agents",
                json=dict(
                    name=m["name"],
                    model=m["name"],
                    provider="Ollama",
                    timeout=180,
                    steps=5,
                ),
            ).json()
            group = c.post(
                "/api/batch",
                json=dict(
                    agents=[a["id"]],
                    cases=[dict(prompt=p, tool=t, expected=v) for p, t, v in cases],
                ),
            ).json()
            print(m["name"], group, flush=True)
            for _ in range(580):
                rows = [
                    r for r in c.get("/api/state").json()["runs"] if r["batch"] == group
                ]
                if len(rows) == 3 and not any(
                    r["status"] in ("排队中", "执行中") for r in rows
                ):
                    break
                time.sleep(1)
            for row in rows:
                r = c.get("/api/run/" + row["id"]).json()
                print(
                    r["case"]["tool"],
                    r["status"],
                    r["answer"][:80],
                    r["passed"],
                    row["calls"],
                    r["tokens"],
                    r["ms"],
                    flush=True,
                )
                results.append({**r, "model": m["name"]})
            (root / ".cache/local-results.json").write_text(
                json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8"
            )
