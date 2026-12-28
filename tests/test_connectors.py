"""隔离环境验证多来源接入，测试不依赖真实会话。"""

import json
import sqlite3
import zstandard
from backend.observe import events
from backend.observe.streams import JsonStream
from backend.observe.connectors import (
    Registry,
    configured,
    dsh_logs,
    workbuddy_logs,
    from_logs,
)
from backend.observe.hub import Hub
from backend.store import SQLStore


def line(**row):
    return (json.dumps(row) + "\n").encode()


def frame(data):
    return zstandard.ZstdCompressor().compress(data)


def fixtures(root):
    # 两个来源有意使用相同会话编号和调用编号，验证隔离
    d, w = root / "d", root / "w"
    project = root / "demo"
    project.mkdir()
    for sub in [
        d / "storages/session_projcache/sessions",
        d / "sessions/group/one",
        w / "projects/demo",
    ]:
        sub.mkdir(parents=True)
    (d / "storages/workspace.json").write_text(
        json.dumps(
            {
                "tables": {
                    "workspaces": {
                        "a": {
                            "path": str(project),
                            "title": "开发",
                            "sessionIds": ["one"],
                        }
                    }
                }
            }
        )
    )
    (d / "storages/session_projcache/sessions/one.json").write_text(
        json.dumps({"record": {"rows": {"title": {"val": "压缩日志"}}}})
    )
    dz = d / "sessions/group/one/session.v4.jsonl.zstd"
    wb = w / "projects/demo/one.jsonl"
    dz.touch()
    wb.touch()
    db = sqlite3.connect(w / "workbuddy.db")
    db.execute(
        "create table sessions(id,title,custom_title,cwd,updated_at,deleted_at,is_background_automation)"
    )
    db.execute(
        "insert into sessions values('one','基本','重命名',?,1,null,0)", (str(project),)
    )
    db.commit()
    db.close()
    return (
        dz,
        wb,
        Registry(
            [
                from_logs("dsh", "DSH", d, dsh_logs, events.dsh, True),
                from_logs(
                    "workbuddy", "WorkBuddy", w, workbuddy_logs, events.workbuddy
                ),
            ]
        ),
    )


def append(path, data):
    with path.open("ab") as f:
        f.write(data)


def test_sources(tmp_path):
    dz, wb, registry = fixtures(tmp_path)
    root = tmp_path / "demo"
    store = SQLStore("sqlite://")
    # 内存库不跨线程，按 Hub 同步接口推进时间
    hub = Hub(store, root, registry=registry)
    other = Hub(store, root, registry=registry)
    items = registry.list([], root)["sessions"]
    assert {x["name"] for x in items} == {"重命名", "压缩日志"}
    assert all(x["directory"] == str(root) for x in items)
    hub.start("dsh:one")
    other.start("workbuddy:one")
    data = frame(
        line(
            type="tool/call",
            time=1700000000000,
            data=dict(name="Read", callId="c", arguments="private-raw"),
        )
        + line(
            type="tool/result",
            time=1700000000123,
            data=dict(
                message=dict(toolCallId="c", isError=False, content="private-output")
            ),
        )
    )
    append(dz, data[:17])
    hub.tick()
    assert len(hub.queue) == 1
    append(dz, data[17:])
    append(
        wb,
        line(type="function_call", callId="c", name="Write", timestamp=1700000000000)
        + line(
            type="function_call_result",
            callId="c",
            status="incomplete",
            timestamp=1700000000010,
        ),
    )
    for h in (hub, other):
        h.tick()
        h.tick()
        assert len(h.queue) == 3 and "private" not in str(h.queue)
    assert hub.queue[-1]["elapsed"] == 123 and "alert" not in hub.queue[-1]
    assert other.queue[-1]["alert"] and other.queue[-1]["tool"] == "Write"
    hub.control("pause")
    append(dz, data)
    hub.control("resume")
    append(dz, data)
    hub.tick()
    assert len(hub.queue) == 7
    for h in (hub, other):
        h.control("stop")
    assert {r["provider"] for r in store.rows("observation_index")} == {
        "dsh",
        "workbuddy",
    }


def test_custom(tmp_path):
    # 自定义映射只加载本地 JSON 声明，忽略未知事件和不完整行
    (tmp_path / "example.json").write_text(
        json.dumps(
            dict(
                logs=str(tmp_path),
                fields={"type": "meta.op", "name": "meta.tool"},
                events={"invoke": "call"},
            )
        )
    )
    session = tmp_path / "sample.jsonl"
    session.touch()
    registry = Registry(configured(tmp_path))
    adapter, stream = registry.open("custom-example:sample.jsonl", tmp_path, False)
    data = line(id="c", meta={"op": "invoke", "tool": "Read"})
    append(session, data[:-1])
    assert not stream.read()
    append(session, b"\n")
    assert stream.read()[0]["tool"] == "Read"
    assert not stream.read()


def test_formats(tmp_path):
    # 文件导出的 Hooks 和 OTLP 工具跨度都走通用事件接口
    hook = events.hooks(
        dict(hook_event_name="PreToolUse", tool_use_id="k", tool_name="Read")
    )
    assert hook["kind"] == "tool"
    span = dict(
        spanId="s",
        startTimeUnixNano="1700000000000000000",
        endTimeUnixNano="1700000001000000000",
        attributes=[dict(key="gen_ai.tool.name", value=dict(stringValue="Read"))],
    )
    start, end = events.otlp(
        dict(resourceSpans=[dict(scopeSpans=[dict(spans=[span])])])
    )
    assert start["key"] == end["key"] and end["ts"] - start["ts"] == 1
    assert not events.workbuddy(dict(type="reasoning", content="secret"))


def test_backfill(tmp_path):
    # 回填仅包含最近一轮；接入时遇到未完成的旧帧不应卡死
    path = tmp_path / "stream.zstd"
    task = frame(line(type="turn/start", time=1700000000000))
    path.write_bytes(task + task)
    s = JsonStream(path, events.dsh, True, True)
    assert len(s.read()) == 1 and not s.read()
    append(path, task[:10])
    s = JsonStream(path, events.dsh, True)
    append(path, task[10:] + task)
    assert len(s.read()) == 1 and not s.read()


def test_file_pairing(tmp_path):
    # 真实客户端返回完整路径，回读操作不能抢占归属。兼容文件先于日志到达的情况
    from backend.observe.correlation import correlate, link
    from backend.observe.events import event

    raw = json.dumps(
        dict(file_path=str(tmp_path / "result.txt"), content="secret-body")
    )
    for late in (True, False):
        history = []
        change = dict(kind="file", path="result.txt", ts=10.2)
        if late:
            history.append(change)
        correlate(event("call", 10, "w", "Write", raw), history, tmp_path)
        correlate(event("call", 10.3, "r", "read", raw), history, tmp_path)
        if not late:
            link(change, history)
        assert change["key"] == "w" and "secret-body" not in str(history)
        assert history[-1]["action"] == "读取文件 · result.txt"
    other = correlate(event("call", 11, "x", "write", raw), [], tmp_path / "other")
    assert other["refs"] == []
