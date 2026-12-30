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
    # 新服务不再注入模型或桌面执行器。
    service = Bench(Hub(db, discover=dict))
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


def test_old_dispatch_disabled(bench):
    # 旧页面即使带上桌面同意标志，也不能触发桌面操作。
    app = FastAPI()
    app.include_router(bench.routes())
    with TestClient(app) as c:
        assert (
            c.post(
                "/api/bench",
                json={"targets": ["codex", "dsh"], "cases": ["sales"], "desktop": True},
            ).status_code
            == 422
        )
        assert (
            c.post(
                "/api/bench", json={"targets": ["codex", "dsh"], "goal": "测试"}
            ).status_code
            == 400
        )
        assert not bench.active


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
