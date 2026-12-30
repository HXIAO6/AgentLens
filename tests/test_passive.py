"""用隔离 JSONL 和压缩日志覆盖三种来源，不启动或读取本机客户端。"""

import json
import time

import zstandard
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.bench.api import Bench, Compare
from backend.evaluation.results import task_card
from backend.observe.api import routes
from backend.observe.connectors import Registry, Source
from backend.observe.events import dsh, workbuddy
from backend.observe.hub import Hub
from backend.store import SQLStore


def setup_demo(root):
    # 每个来源用单独文件，模拟工作区的会话索引。
    sources = []
    for key, decode in [("codex", None), ("dsh", dsh), ("workbuddy", workbuddy)]:
        folder = root / key
        folder.mkdir(exist_ok=True)

        def scan(history, base, k=key):
            return [], {k + ":" + p.stem: p for p in (root / k).glob("*.log")}

        sources.append(Source(key, key, scan, decode, True, key == "dsh"))
    return Bench(
        Hub(
            SQLStore("sqlite:///" + str(root / "passive.db")),
            root,
            registry=Registry(sources),
        )
    )


def append(root, k, *items):
    # 模拟每次写盘提交的新帧。
    text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in items).encode()
    with (root / k / "sample.log").open("ab") as f:
        f.write(zstandard.ZstdCompressor().compress(text) if k == "dsh" else text)


def example(key, goal):
    t = "2026-01-01T12:01:00Z"
    if key == "codex":
        return [
            dict(timestamp=t, type=kind, payload=body)
            for kind, body in [
                ("event_msg", dict(type="user_message", message=goal)),
                (
                    "response_item",
                    dict(
                        type="function_call",
                        name="read",
                        arguments='{"path":"sample.txt"}',
                        call_id="a",
                    ),
                ),
                (
                    "response_item",
                    dict(
                        type="function_call_output",
                        call_id="a",
                        output="Process exited with code 0",
                    ),
                ),
                ("event_msg", dict(type="task_complete")),
            ]
        ]
    if key == "dsh":
        return [
            dict(time=t, type=kind, data=data)
            for kind, data in [
                ("user/message", {"content": [{"type": "text", "text": goal}]}),
                (
                    "tool/call",
                    dict(
                        callId="q",
                        name="write",
                        arguments={"path": "hello.py", "content": "secret-body"},
                    ),
                ),
                ("tool/result", dict(message={"toolCallId": "q", "isError": False})),
                ("turn/end", {}),
            ]
        ]
    return [
        dict(timestamp=t, type="message", role="user", content=goal),
        dict(
            timestamp=t,
            type="function_call",
            name="read",
            arguments={"path": "x.txt"},
            callId="w",
        ),
        dict(timestamp=t, type="function_call_result", callId="w", status="completed"),
        dict(timestamp=t, type="acp-terminal-state"),
    ]


def test_auto(tmp_path):
    b = setup_demo(tmp_path)
    targets = ["codex", "dsh", "workbuddy"]
    for k in targets:
        append(tmp_path, k, *example(k, "其他任务"))
    key = b.create(
        Compare(goal="共同任务", targets=targets, confirmed=True, readonly=True)
    )
    prompt = b.detail(key)["prompt"]
    for k in targets:
        append(tmp_path, k, *example(k, "其他请求"), *example(k, prompt)[:2])
    b.tick()
    data = b.detail(key)
    assert len(b.hub.peers) == 3 and task_card(data)["observed"] == 3
    for job in data["jobs"]:
        assert job["status"] == "执行中"
        assert [r["kind"] for r in job["events"]] == ["system", "task", "tool"]
        append(
            tmp_path,
            job["target"],
            *example(job["target"], prompt)[2:],
            *example(job["target"], "后续任务"),
        )
    b.tick()
    data = b.detail(key)
    assert not b.hub.peers and data["status"] == "完成"
    assert "secret-body" not in str(data) and "其他任务" not in str(data)
    for j in data["jobs"]:
        assert [e["kind"] for e in j["events"]].count("tool") == 1
        assert [e["kind"] for e in j["events"]].count("result") == 1
    ids = [j["observation"] for j in data["jobs"]]
    linked = b.detail(b.create(Compare(goal="回顾", history=ids)))
    assert len(linked["jobs"]) == 3
    b.db.remove("observation_index", ids[0])
    assert "已删除" in b.detail(linked["id"])["jobs"][0]["error"]
    b.db.engine.dispose()


def test_cancel(tmp_path):
    b = setup_demo(tmp_path)
    key = b.create(Compare(goal="任务", targets=["codex", "dsh"], confirmed=True))
    prompt = b.detail(key)["prompt"]
    # 工具输出和助手复述不能匹配；新的用户消息终止本轮。
    append(
        tmp_path,
        "codex",
        {"timestamp": 1, "type": "message", "role": "assistant", "content": prompt},
    )
    append(tmp_path, "dsh", *example("dsh", prompt)[:2], *example("dsh", "下一轮"))
    b.tick()
    jobs = b.detail(key)["jobs"]
    assert jobs[0]["status"] == "等待" and jobs[1]["status"] == "中断"
    assert len([e for e in jobs[1]["events"] if e["kind"] == "tool"]) == 1
    b.stop(key)
    assert not b.active and not b.hub.peers
    b.db.engine.dispose()


def test_background(tmp_path):
    b = setup_demo(tmp_path)
    app = FastAPI()
    app.include_router(b.routes())
    app.include_router(routes(b.hub))
    with TestClient(app) as client:
        key = client.post(
            "/api/bench",
            json=dict(goal="分析", targets=["codex", "dsh"], confirmed=True),
        ).json()
        prompt = client.get("/api/bench/" + key).json()["prompt"]
        append(tmp_path, "codex", *example("codex", prompt)[:2])
        for _ in range(45):
            state = client.get("/api/observe/state").json()
            if state["active"]:
                break
            time.sleep(0.08)
        assert state["active"] and state["run"]["eventsOnly"]
        assert client.post("/api/observe/control/pause").status_code == 409
        assert client.post("/api/bench/" + key + "/stop").is_success
        assert not b.hub.peers
    b.db.engine.dispose()


def test_rotation_and_expiry(tmp_path):
    # 文件截断或替换后不能把后续无关会话接到原任务上。
    b = setup_demo(tmp_path)
    key = b.create(Compare(goal="检查", targets=["codex", "dsh"], confirmed=True))
    prompt = b.detail(key)["prompt"]
    append(tmp_path, "codex", *example("codex", prompt.replace("\n", "\r\n"))[:2])
    b.tick()
    assert len(b.hub.peers) == 1
    (tmp_path / "codex" / "sample.log").write_text("", encoding="utf8")
    b.tick()
    job = b.detail(key)["jobs"][0]
    assert job["status"] == "中断" and not b.hub.peers
    saved = b.db.get("bench", key)
    saved["expires"] = time.time() - 1
    b.save(saved)
    append(tmp_path, "dsh", *example("dsh", prompt))
    b.tick()
    assert not b.active and not b.detail(key)["jobs"][1].get("observation")
    b.db.engine.dispose()


def test_ambiguous(tmp_path):
    # 两处同时收到完整任务，不能由文件顺序决定归属。
    b = setup_demo(tmp_path)
    key = b.create(Compare(goal="检查", targets=["codex", "dsh"], confirmed=True))
    prompt = b.detail(key)["prompt"]
    append(tmp_path, "codex", *example("codex", prompt))
    (tmp_path / "codex" / "second.log").write_bytes(
        (tmp_path / "codex" / "sample.log").read_bytes()
    )
    b.tick()
    assert not b.hub.peers and b.detail(key)["jobs"][0]["status"] == "中断"
    b.stop(key)
    b.db.engine.dispose()


def test_strategy(tmp_path, monkeypatch):
    # DSH 自动附带上下文不能切断本轮。模拟云端检查匿名化、引用校验和保存。
    from backend.bench import strategy

    b = setup_demo(tmp_path)
    key = b.create(Compare(goal="私有原题", targets=["codex", "dsh"], confirmed=True))
    prompt = b.detail(key)["prompt"]
    seq = example("dsh", prompt)
    seq[0]["data"]["source"] = {"kind": "user"}
    append(
        tmp_path,
        "dsh",
        seq[0],
        dict(
            type="user/message",
            data=dict(source=dict(kind="skill-catalog"), content="上下文"),
        ),
        *seq[1:],
    )
    append(tmp_path, "codex", *example("codex", prompt))
    b.tick()
    assert b.detail(key)["status"] == "完成"
    app = FastAPI()
    app.include_router(b.routes())
    client = TestClient(app)
    url = "/api/bench/" + key + "/strategy"
    step = dict(
        id=3, action="写入", flags=["写入"], area="未知", seconds=0, result="明确成功"
    )
    track = dict(
        steps=[step],
        alerts=0,
        partial=False,
        mixed=False,
        seconds=0,
        tokens=None,
        repeated=0,
        failures=0,
        recovered=0,
    )
    body = dict(
        agent="x",
        model="m",
        endpoint="https://example.org",
        confirmed=False,
        tracks=[track, track],
    )
    assert client.post(url, json=body).status_code == 400
    body["confirmed"] = True
    monkeypatch.setattr(
        strategy,
        "cloud_choices",
        lambda db: [(dict(id="x", model="m"), body["endpoint"])],
    )
    ref = 999

    async def remote(agent, messages, tools):
        assert not tools and all(
            x not in str(messages)
            for x in ("私有原题", "hello.py", "上下文", "secret-body")
        )
        return dict(
            content=json.dumps(
                dict(
                    conclusion="请核对",
                    participants=[
                        dict(label=x, strategy="写入", cost="未知", evidence=[ref])
                        for x in "BA"
                    ],
                )
            )
        ), 42

    monkeypatch.setattr(strategy, "remote", remote)
    step["raw"] = "禁止发送"
    assert client.post(url, json=body).status_code == 422
    del step["raw"]
    assert client.post(url, json=body).status_code == 502
    ref = 3
    response = client.post(url, json=body)
    assert response.status_code == 200, response.text
    saved = b.db.get("bench", key)
    assert saved["strategy"]["participants"][0]["label"] == "A"
    assert "events" not in saved["jobs"][0]
