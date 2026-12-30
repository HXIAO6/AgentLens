"""用固定时间和虚构事件测试，禁止访问真实客户端与云端。"""

from threading import RLock
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.observe import audit, diagnosis
from backend.observe.events import dsh
from backend.observe.health import analyze
from backend.observe.hub import Hub
from backend.store import SQLStore


def call(i, sig="a"):
    return dict(
        id=i,
        kind="tool",
        title="Read",
        key=str(i),
        signature=sig,
        ts=i,
        refs=["private.txt"],
    )


def task(i, title="任务开始"):
    return dict(id=i, kind="task", title=title, ts=i)


def codes(rows, now=100):
    return [a["code"] for a in analyze(rows, now)["alerts"]]


def test_waiting():
    # 未开工、正常结束、主动暂停以及等待下一轮输入均不提示停滞。
    assert not codes([], 999)
    assert not codes([task(2)], 301)
    assert codes([task(2)], 302) == ["idle"]
    assert not codes([task(1), task(2, "任务结束")], 999)
    assert not codes([task(1), call(2), dict(kind="system", title="已暂停采集")], 999)
    assert not codes(
        [call(1), dict(kind="result", title="已完成", ts=2, id=2, key="1")], 999
    )
    assert codes([task(1), call(2), call(303)], 304) == ["pending"]
    assert not analyze([task(1)], 404, 400)["alerts"]


def test_loop():
    # 跨任务、正常等待、不同分段和有文件进展的请求不能误计。
    assert codes([call(i) for i in range(8)]) == ["repeat"]
    assert codes([call(i, str(i % 2)) for i in range(9)]) == ["loop"]
    assert not codes([call(i, str(i)) for i in range(8)])
    assert not codes([{**call(i), "tool": "wait"} for i in range(8)])
    assert not codes([call(1), call(2), task(3), call(4), call(5)])
    assert not codes(
        [call(1), call(2), dict(kind="file", id=3, ts=3), call(4), call(5)]
    )
    events = []
    for i in range(4):
        events.extend(
            [
                call(i),
                dict(
                    kind="result", key=str(i), ts=i + 1, id=i + 10, title="失败", code=1
                ),
            ]
        )
    assert "fail" in codes(events)


def test_usage():
    def point(i, n, cached):
        return dict(kind="usage", ts=i, id=i, total=n, cached=cached)

    # 读数中断、长间隔、缓存增加和新任务首条不能被当作一分钟开销。
    a = point(1, 100, 90)
    assert not codes([a, point(2, 60000, 59000)])
    assert not codes([a, point(100, 60000, 90)])
    assert not codes([a, task(2), point(3, 60000, 90)])
    assert not codes([a, point(2, 10, 0)])
    assert codes([a, point(21, 18000, 90), point(32, 36000, 90)]) == ["burst"]
    assert codes([point(i, i * 100, 0) for i in range(5)] + [point(6, 22500, 0)]) == [
        "burst"
    ]


def test_dsh_steps(tmp_path):
    def step(i):
        return dsh(
            {
                "type": "assistant/message",
                "time": i,
                "data": {
                    "turn": 1,
                    "step": i,
                    "message": "private",
                    "usage": {
                        "totalTokens": 28773,
                        "inputTokens": 4167,
                        "outputTokens": 158,
                        "cacheReadTokens": 24448,
                    },
                },
            }
        )

    h = Hub(SQLStore("sqlite:///:memory:"), tmp_path)
    h.active = dict(id="x", count=0, total=None)
    h.state = "采集中"
    h.tail = SimpleNamespace(read=lambda: [step(1), step(1), step(2)])
    h.tick(False)
    report = analyze(h.queue, 3)
    assert len(h.queue) == 2 and "private" not in str(h.queue)
    assert report["total"] == 57546 and report["fresh"] == 8650 and not report["alerts"]


def test_private_diagnosis(monkeypatch):
    # 诊断只允许由当前会话和已有模型生成，不能发送原始事件或伪造引用。
    class Store:
        def rows(self, kind):
            return [
                {"id": "m", "name": "test", "provider": "DeepSeek", "model": "demo"}
            ]

    calls = []

    async def remote(agent, messages, tools):
        assert not tools
        assert "private" not in str(messages)
        calls.append(1)
        return {
            "content": '{"conclusion":"重复调用","advice":"检查参数","evidence":['
            + ("2" if len(calls) == 1 else "987")
            + "]}"
        }, 50

    monkeypatch.setattr(audit, "credentials", lambda agent: "demo")
    monkeypatch.setattr(diagnosis, "remote", remote)
    hub = SimpleNamespace(
        lock=RLock(),
        active={"id": "one", "started": 0, "providerName": "demo"},
        peers={},
        state="采集中",
        error="",
        queue=[task(1), call(2, "private")],
    )
    app = FastAPI()
    app.include_router(audit.audit_routes(Store(), hub))
    with TestClient(app) as c:
        path = "/api/observe/audit/"
        assert c.get(path + "health").json()[0]["calls"] == 1
        ask = dict(
            run="one",
            first=1,
            model="demo",
            agent="m",
            confirmed=True,
            question="慢在哪里",
            endpoint=c.get(path + "models").json()[0]["endpoint"],
        )
        for change in [
            {"confirmed": False},
            {"first": 3},
            {"endpoint": "https://example.org"},
            {"run": "other"},
        ]:
            assert c.post(path + "diagnose", json={**ask, **change}).status_code >= 400
        assert not calls
        assert c.post(path + "diagnose", json=ask).status_code == 200
        assert c.post(path + "diagnose", json=ask).status_code == 502
        hub.state = "暂停"
        assert not c.get(path + "health").json()


def test_sustained_spend():
    # 每分钟都低于突增线，总消耗达到阈值仍须提示。
    rows = [
        dict(id=i, ts=i * 60, kind="usage", total=i * 10000, cached=0)
        for i in range(12)
    ]
    assert codes(rows, 800) == ["budget"]
