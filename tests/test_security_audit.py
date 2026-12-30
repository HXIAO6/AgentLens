"""云审计使用模拟连接，确认任何未授权、过期或包含原始内容的请求都不出站。"""

from collections import deque
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.observe import audit
from backend.observe.correlation import correlate
from backend.observe.events import event


def test_consent_and_evidence(monkeypatch):
    calls = []

    class Store:
        def rows(self, kind):
            return [dict(id="a", name="模拟配置", model="test", provider="DeepSeek")]

    async def remote(agent, messages, tools):
        assert not tools
        calls.append(messages)
        return {
            "content": '{"findings":[]}'
            if len(calls) == 1
            else '{"findings":[{"category":"异常操作","evidence":[999],"reason":"测试无效引用","advice":"检查数据"}]}'
        }, 10

    monkeypatch.setattr(audit, "credentials", lambda agent: "test-only")
    monkeypatch.setattr(audit, "remote", remote)
    app = FastAPI()
    app.include_router(audit.audit_routes(Store()))
    with TestClient(app) as c:
        path = "/api/observe/audit"
        model = c.get(path + "/models").json()[0]
        step = dict(
            id=1, action="读取", area="前端", result="明确成功", flags=[], seconds=0
        )
        data = dict(
            task="只读排查", readOnly=True, offline=False, area="不限", steps=[step]
        )
        body = dict(
            agent="a",
            model="test",
            endpoint=model["endpoint"],
            confirmed=True,
            snapshot=data,
        )
        assert c.post(path, json={**body, "confirmed": False}).status_code == 400
        assert (
            c.post(path, json={**body, "endpoint": "https://example.org"}).status_code
            == 409
        )
        for invalid in (
            {"raw": "private"},
            {"flags": ["private"]},
            {"action": "private"},
        ):
            assert (
                c.post(
                    path,
                    json={**body, "snapshot": {**data, "steps": [{**step, **invalid}]}},
                ).status_code
                == 422
            )
        assert not calls
        assert c.post(path, json=body).json() == {"findings": [], "tokens": 10}
        assert "private" not in str(calls) and "test-only" not in str(calls)
        assert c.post(path, json=body).status_code == 502
        assert len(calls) == 2


def test_observation_scope(tmp_path):
    # 所有命令只是传入解析器的字符串，不执行任何文件或网络操作。
    def observe(command):
        return correlate(
            event("call", 1, "demo", "exec_command", {"cmd": command}),
            deque(),
            tmp_path,
        )

    assert not observe("Get-Content .env.example").get("risks")
    assert observe("Get-Content .env")["fileMode"] == "read"
    assert observe("Get-Content backend/demo.py; Set-Content frontend/demo.ts test")[
        "refs"
    ] == ["frontend/demo.ts"]
    assert (
        observe("curl -t example https://example.org")["risks"][0]["title"]
        == "外部网络请求"
    )
    assert (
        observe("curl --json '{}' https://example.org")["risks"][0]["title"]
        == "外部数据提交"
    )
