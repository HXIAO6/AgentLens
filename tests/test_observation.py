"""观测器回归。只用临时目录和虚构日志，不访问真实聊天或线上数据库。"""

import json
from collections import deque
from copy import deepcopy

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.observe.api import routes
from backend.observe.correlation import correlate, link
from backend.observe.desktop import Tail, recent_offset
from backend.observe.files import changes, snapshot
from backend.observe.hub import Hub


def line(kind, family="response_item", **values):
    record = {
        "type": family,
        "timestamp": "2026-01-01T00:00:00Z",
        "payload": {"type": kind, **values},
    }
    return (json.dumps(record) + "\n").encode()


def test_incremental(tmp_path):
    # 开始位置只允许回填末轮。半行不能提前消费或在补齐时重复解析
    p = tmp_path / "log"
    raw = line(
        "function_call",
        call_id="job",
        name="read",
        arguments="Get-Content backend/main.py",
    )
    p.write_bytes(
        line("task_complete", "event_msg")
        + line("task_started", "event_msg")
        + raw[:-5]
    )
    tail = Tail(p, recent_offset(p))
    assert [e["title"] for e in tail.read()] == ["任务开始"]
    with p.open("ab") as f:
        f.write(
            raw[-5:]
            + line("reasoning", text="not-for-display")
            + line("message", content="private")
        )
        f.write(line("function_call_output", call_id="job", output='{"exit_code":2}'))
    history = deque()
    for row in tail.read():
        correlate(row, history)
    assert len(history) == 2 and tail.read() == []
    assert history[1]["tool"] == "read" and history[1]["alert"]
    assert "raw" not in history[0] and "private" not in str(history)


def test_files(tmp_path):
    # 代码差异有展示上限，敏感文件和数据库目录不会进入索引
    (tmp_path / "data").mkdir()
    for f in ("data/output.py", "auth.json", ".env", "secrets.txt"):
        (tmp_path / f).write_text("hidden")
    source = tmp_path / "main.py"
    source.write_text("password = 'sample-value'\n")
    old = snapshot(tmp_path, {})
    assert list(old) == ["main.py"]
    first = list(changes({}, old))[0]
    assert first["title"] == "新增" and "sample-value" not in str(first)
    source.write_text("value = 12345\n")
    updated = snapshot(tmp_path, old)
    event = list(changes(old, updated))[0]
    assert event["plus"] == 1 and event["minus"] == 1
    assert not list(changes(updated, snapshot(tmp_path, updated)))
    source.rename(tmp_path / "app.py")
    renamed = snapshot(tmp_path, updated)
    assert list(changes(updated, renamed))[0]["title"] == "重命名"
    assert list(changes(renamed, {}))[0]["title"] == "删除"


def test_attribution():
    # 工具请求提过相同路径，只能算时间和路径相关。过期证据不再使用
    h = deque()
    for i in range(4):
        correlate(
            {
                "kind": "tool",
                "ts": i,
                "key": str(i),
                "title": "exec",
                "raw": "Get-Content backend/main.py",
            },
            h,
        )
    assert "alert" in h[-1]
    change = {"path": "backend/main.py", "ts": 5}
    link(change, h)
    # 明确的只读指令不能作为写入来源，即使路径与时间相同。
    assert "key" not in change
    correlate(
        {
            "kind": "tool",
            "title": "exec",
            "key": "write",
            "ts": 4,
            "raw": "Set-Content backend/main.py demo",
        },
        h,
    )
    link(change, h)
    assert change["key"] == "write"
    other = {"path": "backend/main.py", "ts": 100}
    link(other, h)
    assert other["relation"] == "来源未知" and "key" not in other
    sensitive = correlate(
        {"kind": "tool", "title": "exec", "raw": "Get-Content .env"}, h
    )
    assert sensitive["alert"] and not sensitive["refs"]


def test_patch_examples_are_not_commands():
    # 日志里的文件补丁更新了测试代码，里面的指令没有实际执行
    patch = "*** Begin Patch\n*** Add File: 软著/tests/test_observation.py\n+Get-Content .env\n*** End Patch"
    h = deque([{"kind": "file", "ts": 20, "path": "tests/test_observation.py"}])
    row = correlate(
        {
            "kind": "tool",
            "title": "apply_patch",
            "key": "patch",
            "ts": 21,
            "raw": patch,
        },
        h,
    )
    assert "alert" not in row and row["refs"] == ["tests/test_observation.py"]
    assert h[0]["key"] == "patch"


class Memory:
    # 注入内存存储，保留与正式仓库一致的独立快照语义
    def __init__(self):
        self.data = {}

    def get(self, kind, key):
        return deepcopy(self.data.get((kind, key)))

    def put(self, kind, item):
        self.data[kind, item["id"]] = deepcopy(item)

    def rows(self, kind):
        return [deepcopy(v) for (table, _), v in self.data.items() if table == kind]

    def remove(self, kind, key):
        # 仅在测试仓库删除，绝不操作真实会话
        self.data.pop((kind, key), None)


def test_multiple_sessions_and_pages(tmp_path):
    # 用不同目录和两份人工事件源验证每个会话的独立暂停与归属
    paths = {}
    for sid in ("a", "b"):
        path = tmp_path / (sid + ".log")
        path.write_bytes(b"")
        paths[sid] = (path, 1)
    project = tmp_path / "child"
    project.mkdir()
    hub = Hub(Memory(), tmp_path, lambda: paths)
    app = FastAPI()
    app.include_router(routes(hub))
    c = TestClient(app, base_url="http://testserver/api/observe/")
    one = c.post("start", json={"session": "a", "label": "甲"}).json()
    two = c.post(
        "start", json={"session": "b", "label": "乙", "directory": str(project)}
    ).json()
    assert len(c.get("state").json()["current"]) == 2
    assert c.post("start", json={"session": "b"}).status_code == 409
    assert c.post("control/pause", params={"key": two}).is_success
    assert hub.state == "采集中" and hub.peers[two].state == "暂停"
    assert c.post("clear", json=[one, two]).status_code == 409
    for _ in range(7):
        with paths["a"][0].open("ab") as file:
            file.write(line("task_started", "event_msg") * 100)
        hub.tick()
    assert len(hub.queue) == 600
    data = c.get("state", params={"key": one, "part": 8}).json()
    assert data["pages"] == 8 and data["run"]["events"][0]["id"] == 1
    assert c.post("control/stop", params={"key": one}).is_success
    assert c.post("clear", json=[one]).json() == 1
    assert hub.store.get("observation_page", one + "-0") is None
    assert c.get("state").json()["active"] == two
    assert c.post("control/stop", params={"key": two}).is_success
    assert paths["a"][0].exists()


def test_api_lifecycle(tmp_path):
    # 浏览器暂停后不补录间隔内的命令，切换会话前先停止当前采集
    log = tmp_path / "sample.log"
    log.write_bytes(b"")
    hub = Hub(Memory(), tmp_path, lambda: {"local": (log, 1)})
    app = FastAPI()
    app.include_router(routes(hub))
    c = TestClient(app, base_url="http://testserver/api/observe/")
    assert c.post("start", json={"session": "../invalid"}).status_code == 400
    key = c.post("start", json={"session": "local"}).json()
    with pytest.raises(ValueError):
        hub.start("local")
    assert c.post("control/pause").is_success
    log.write_bytes(line("task_started", "event_msg"))
    (tmp_path / "paused.py").write_text("hidden")
    assert c.post("control/resume").is_success
    hub.tick()
    assert len(hub.queue) == 3
    (tmp_path / "new.py").write_text("x=2")
    hub.tick()
    data = c.get("state").json()
    assert data["run"]["events"][-1]["path"] == "new.py"
    assert "run" not in c.get("state", params={"version": data["version"]}).json()
    assert c.post("control/stop").is_success
    history = c.get("state", params={"key": key}).json()
    assert not history["active"] and history["run"]["ended"]


def test_session_names_and_scope(tmp_path):
    # 仅构造索引，不依赖用户的真实聊天和 Codex 数据库
    import sqlite3
    from backend.observe.catalog import catalog

    root = tmp_path / "project"
    child = root / "app"
    child.mkdir(parents=True)
    index = tmp_path / "session_index.jsonl"
    index.write_text(
        '{"id":"a","thread_name":"原名"}\ninvalid\n{"id":"a","thread_name":"新名"}',
        encoding="utf-8",
    )
    db = sqlite3.connect(tmp_path / "state_5.sqlite")
    db.execute("CREATE TABLE threads(id TEXT,cwd TEXT)")
    db.execute("INSERT INTO threads VALUES(?,?)", ("a", str(root)))
    db.commit()
    db.close()
    found = {"a": (None, 2), "b": (None, 1)}
    rows = catalog(found, [], root, tmp_path)
    assert rows[0]["name"] == "新名" and rows[0]["directory"] == str(root)
    assert not rows[1]["directory"]
    past = [dict(session="a", directory=str(child), started=1)]
    assert catalog(found, past, root, tmp_path)[0]["directory"] == str(child)
    # 失效的历史子目录不能扩大到父项目
    past[0]["directory"] = str(root / "missing")
    assert not catalog(found, past, root, tmp_path)[0]["directory"]


def test_group_catalog(tmp_path):
    # 项目名称取自 Codex，目录只用作归组依据和展示
    import sqlite3
    from backend.observe.catalog import catalog

    with sqlite3.connect(tmp_path / "state_5.sqlite") as db:
        db.execute("create table projects(id,name,position)")
        db.execute("create table project_roots(project_id,path,position)")
        db.execute("insert into projects values ('p','实验组',0)")
        db.execute("insert into project_roots values ('p',?,0)", (str(tmp_path),))
        db.execute("create table threads(id,source,thread_source,cwd,archived)")
        db.executemany(
            "insert into threads values (?,'vscode',?,?,?)",
            [(str(i), "user", str(tmp_path), 0) for i in range(82)]
            + [("hidden", "guardian_review", "", 0), ("old", "user", "", 1)],
        )
    db.close()
    rows = catalog(
        {"0": (None, 2), "hidden": (None, 3), "old": (None, 4)}, [], tmp_path, tmp_path
    )
    assert len(rows) == 82 and sum(r["available"] for r in rows) == 1
    assert all(
        r["projectName"] == "实验组" and r["projectRoot"] == str(tmp_path) for r in rows
    )
