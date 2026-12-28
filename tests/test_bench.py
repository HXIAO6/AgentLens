"""小型虚拟评测，回归测试不派发真实桌面会话。"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.bench import judge, tasks
from backend.bench.api import Bench
from backend.bench.desktop import identified
from backend.bench.live import observe_cli
from backend.observe.hub import Hub
from backend.runner import Runner
from backend.store import SQLStore

REPORT = "RESULT=170\n## 依据\nA01、A03、A05\n## 建议\n核对最终状态"


def test_file_score(tmp_path):
    folder = tmp_path / "one"
    task = tasks.TASKS["sales"]
    tasks.prepare(folder, task)
    assert tasks.check(folder, task)["score"] == 0
    report = folder / "report.md"
    for content, score in [
        (REPORT, 100),
        (REPORT.replace("170", "171"), 55),
        (REPORT.replace("=", "："), 85),
        (REPORT.replace("A03", "A030"), 80),
        (REPORT + "\nRESULT=0", 55),
    ]:
        report.write_text(content, encoding="utf8")
        assert tasks.check(folder, task)["score"] == score
    report.write_bytes(b"x" * 20000)
    assert tasks.check(folder, task)["score"] == 0


def test_marker_only_new(tmp_path):
    # 复用空会话时，不允许误匹配旧任务或者工具输出
    src = SimpleNamespace(compressed=False)
    path = tmp_path / "test.jsonl"
    message = b'{"type":"user/message","data":"ALmock"}\n'
    path.write_bytes(message + b'{"type":"tool/result","data":"ALmock"}\n')
    assert not identified(src, path, "ALmock", len(message))
    with path.open("ab") as f:
        f.write(message)
    assert identified(src, path, "ALmock", len(message))


def test_judge_schema():
    with pytest.raises(ValidationError):
        judge.Opinion(evidence=True, advice=6, reason="伪评分")


@pytest.fixture
def bench(tmp_path, monkeypatch):
    db = SQLStore(f"sqlite:///{tmp_path / 'bench.db'}")
    monkeypatch.setattr(tasks, "ROOT", tmp_path)
    service = Bench(Hub(db, discover=dict), Runner(db))
    monkeypatch.setattr(
        service,
        "options",
        lambda: [
            {"id": k, "name": k, "mode": "模拟", "enabled": True}
            for k in ("one", "two", "dsh")
        ],
    )
    for key in ["one", "two"]:
        db.put(
            "agents",
            {"id": key, "system": "", "provider": "Ollama", "model": key, "timeout": 1},
        )
    yield service
    db.engine.dispose()


def test_cli_cleanup(bench, tmp_path):
    job = {"id": "fake", "title": "模拟"}
    (tmp_path / "cli").mkdir()
    with observe_cli(bench.hub, tmp_path / "cli", job) as push:
        push("call", "1", "read_file")
        push("result", "1", status="completed")
    assert not bench.hub.peers
    rows = bench.db.get("observation_page", job["observation"] + "-0")["events"]
    assert [r["kind"] for r in rows].count("tool") == 1
    assert any(r["kind"] == "result" for r in rows)


def test_batch(bench, monkeypatch):
    # 双任务、双选手、裁判故障，仍可独立验收并保留四份产物
    async def models():
        return ["qwen"]

    async def broken(*args):
        raise ValueError("模拟离线")

    async def provider(*args):
        return {"content": REPORT}, 100

    monkeypatch.setattr(judge, "judges", models)
    monkeypatch.setattr(judge, "review", broken)
    bench.runner.provider = provider
    app = FastAPI()
    app.include_router(bench.routes())
    with TestClient(app) as c:
        url = "/api/bench"
        for targets in (["dsh"], ["one", "one"], ["missing"]):
            assert (
                c.post(url, json={"targets": targets, "cases": ["sales"]}).status_code
                == 400
            )
        key = c.post(
            url,
            json={
                "targets": ["one", "two"],
                "cases": ["sales", "alarm"],
                "judge": "qwen",
            },
        ).json()

        async def wait():
            await bench.worker

        c.portal.call(wait)
        data = c.get(url + "/" + key).json()
        assert data["status"] == "完成"
        assert len({j["folder"] for j in data["jobs"]}) == 4
        assert all(j["judgeError"] for j in data["jobs"])
        assert [j["score"] for j in data["jobs"]] == [100, 100, 35, 35]


def test_restart(bench):
    b = {
        "id": "expired",
        "status": "运行中",
        "jobs": [{"status": "执行中"}, {"status": "完成"}],
    }
    bench.save(b)
    bench.recover()
    assert [j["status"] for j in bench.db.get("bench", "expired")["jobs"]] == [
        "中断",
        "完成",
    ]
