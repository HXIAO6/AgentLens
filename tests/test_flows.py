"""API 测试使用独立临时数据库，禁止连接正式数据或真实模型。"""

import pytest, time, io
from openpyxl import load_workbook
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # 模块导入之前指定临时路径，避免触碰项目数据
    monkeypatch.setenv("AGENTLENS_DB", f"sqlite:///{tmp_path / 'test.db'}")
    import importlib
    from backend import main

    importlib.reload(main)
    # 给 API 回归提供固定的离线主评结果，禁止测试触发真实 Ollama 推理
    from backend.evaluation import primary

    async def local_models():
        return ["qwen3:test"]

    async def grade(*args):
        return {
            "model": "qwen3:test",
            "answer": 4,
            "instruction": 4,
            "tool": 4,
            "uncertain": False,
            "why": "测试回答",
            "process": "测试过程",
        }

    # 使用独立的模拟裁判，未明确提交裁判编号时不自动判分
    monkeypatch.setattr(primary, "judges", local_models)
    monkeypatch.setattr(primary, "assess", grade)
    with TestClient(main.app, headers={"x-agentlens": "1"}) as c:
        # 服务启动会先恢复当前隔离的凭据，随后设置离线裁判。
        monkeypatch.setattr(main.fixed, "_key", "fixture")
        yield c
    main.db.engine.dispose()


def test_credentials_bound_to_agent_and_url(client):
    # 测试仅检查内存绑定，禁止将任何凭据发送到网络
    from backend.connections import credentials

    body = {
        "name": "连接检查",
        "provider": "兼容接口",
        "base_url": "https://example.invalid/v1/chat/completions",
        "api_key": "dummy-for-tests",
        "model": "sample",
    }
    saved = client.post("/api/agents", json=body).json()
    assert saved["base_url"] == "https://example.invalid/v1"
    assert credentials(saved) == "dummy-for-tests"
    assert "api_key" not in saved
    assert "dummy-for-tests" not in client.get("/api/history/" + saved["id"]).text
    assert "dummy-for-tests" not in client.get("/api/state").text
    assert not credentials({**saved, "base_url": "https://other.invalid"})
    assert not credentials({**saved, "id": "other-agent"})
    for invalid in [
        "http://example.invalid",
        "https://x@y.invalid",
        "https://example.invalid?key=test",
    ]:
        assert (
            client.post("/api/agents", json={**body, "base_url": invalid}).status_code
            == 400
        )


def test_generated_cases_and_custom_tool(client, monkeypatch):
    # 模型响应仅进入草稿，保存后最新用例应排在列表首位
    from backend import main

    async def fake(agent, messages, tools):
        assert not tools and agent["draft"]
        return {
            "content": '[{"prompt":"find_author {}","expected":"林"},{"prompt":"find_author {}"}]'
        }, 20

    monkeypatch.setattr(main.runner, "provider", fake)
    a = client.post(
        "/api/agents", json={"name": "出题", "provider": "Ollama", "model": "test"}
    ).json()
    rows = client.post(
        "/api/cases/generate",
        json={"agent": a["id"], "goal": "查找作者", "count": 2, "suite": "论文"},
    ).json()
    assert len(rows) == 1 and len(client.get("/api/state").json()["cases"]) == 36
    assert client.post("/api/cases/bulk", json=rows).is_success
    assert client.get("/api/state").json()["cases"][0]["suite"] == "论文"
    d = {
        "mode": "提取 JSON 字段",
        "title": "查找作者",
        "first": "author.name",
        "hint": "提供作者对象",
        "id": "find_author",
        "sample": '{"author":{"name":"林"}}',
    }
    assert client.post("/api/custom-tools", json=d).is_success
    assert client.post("/api/custom-tools", json=d).status_code == 409
    assert client.get("/api/state").json()["tools"][0]["id"] == "find_author"
    assert (
        client.post("/api/tools/find_author", json={"value": d["sample"]}).json()[
            "value"
        ]
        == "林"
    )
    agent = client.post(
        "/api/agents", json={"name": "查找", "tools": ["find_author"]}
    ).json()
    group = client.post(
        "/api/batch",
        json={
            "name": "自定义对比",
            "judge_id": "fixed-flash",
            "agents": [agent["id"]],
            "cases": [{"prompt": "find_author " + d["sample"], "expected": "林"}],
        },
    ).json()
    time.sleep(0.5)
    item = client.get("/api/state").json()["runs"][0]
    assert item["batch_name"] == "自定义对比" and item["passed"]
    assert client.post("/api/batch-name/" + group, json={"name": "修订版"}).is_success
    assert client.get("/api/state").json()["runs"][0]["batch_name"] == "修订版"


def test_roundtrip(client):
    state = client.get("/api/state").json()
    agent = state["agents"][0]
    assert len(state["cases"]) == 36
    body = {
        "judge_id": "fixed-flash",
        "agents": [agent["id"]],
        "cases": state["cases"][:2],
    }
    group = client.post("/api/batch", json=body).json()
    agent.update(tools=[])
    assert (
        client.post("/api/agents?key=" + agent["id"], json=agent).json()["version"] == 2
    )
    time.sleep(0.6)
    runs = [r for r in client.get("/api/state").json()["runs"] if r["batch"] == group]
    assert len(runs) == 2 and all(
        r["passed"] and r["agent"]["version"] == 1 for r in runs
    )
    exported = client.post("/api/export/json", json=[r["id"] for r in runs]).json()
    assert client.post("/api/import", json=exported).is_success
    assert client.post("/api/import", json=[{}]).status_code == 422
    assert client.post("/api/batch", json=body).is_success
    time.sleep(0.6)
    assert client.get("/api/state").json()["runs"][0]["alerts"][0]["name"] == "越权请求"


def test_export(client):
    data = [{"prompt": "=1+1", "events": [{"name": "x", "output": "sk-123456789"}]}]
    assert client.post("/api/import", json=data).is_success
    r = client.get("/api/state").json()["runs"][0]
    assert r["alerts"][0]["name"] == "敏感信息"
    results = client.post("/api/export/xlsx", json=[r["id"]])
    sheet = load_workbook(io.BytesIO(results.content)).active
    assert sheet["G2"].data_type == "s"
    assert "sk-123456789" not in client.get("/api/run/" + r["id"]).text


def test_cancel(client):
    state = client.get("/api/state").json()
    client.post(
        "/api/batch",
        json={"agents": [state["agents"][0]["id"]], "cases": state["cases"][:5]},
    )
    r = client.get("/api/state").json()["runs"][0]
    client.post("/api/cancel/" + r["id"], json={})
    time.sleep(0.1)
    assert client.get("/api/run/" + r["id"]).json()["status"] == "取消"


def test_missing_local_model(client, monkeypatch):
    # 已建智能体所选模型被卸载时阻止入队，不尝试联网下载
    from backend import main

    async def empty():
        return {"connected": True, "models": []}

    monkeypatch.setattr(main, "discover", empty)
    agent = client.post(
        "/api/agents", json={"name": "测试", "provider": "Ollama", "model": "missing"}
    ).json()
    r = client.post(
        "/api/batch", json={"agents": [agent["id"]], "cases": [{"prompt": "test"}]}
    )
    assert r.status_code == 400 and "不可用" in r.json()["detail"]


def test_feed(client):
    # 流式上报可在两个请求之间查询进度
    key = client.post(
        "/api/feed", json={"source": "Codex", "records": [{"type": "turn.started"}]}
    ).json()
    assert client.get("/api/run/" + key).json()["status"] == "执行中"
    final = {
        "source": "Codex",
        "key": key,
        "records": [
            {"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}}
        ],
        "final": True,
    }
    assert client.post("/api/feed", json=final).is_success
    assert client.get("/api/run/" + key).json()["tokens"] == 7
    assert client.get("/api/run/" + key).json()["passed"] is None
    assert client.post("/api/feed", json=final).status_code == 409


def test_evaluation_routes(client):
    # 在隔离库验证预览无写入，复评保留人工判定和原始轨迹
    row = client.get("/api/state").json()["runs"][0]
    key = row["id"]
    path = "/api/run/" + key
    body = {"ids": [key], "weights": {"answer": 60, "tool": 20, "instruction": 20}}
    before = client.get(path).json()
    output = client.post("/api/evaluation/compare", json=body).json()
    assert output["weights"] == body["weights"] and client.get(path).json() == before
    assert client.post("/api/inspect/" + key, json={"passed": False}).is_success
    assert client.post("/api/evaluation/rescore", json=body).json() == 1
    after = client.get(path).json()
    assert (
        after["passed"] is False
        and after["events"] == before["events"]
        and after["reviews"]
    )
    assert after["evaluation"]["weights"] == body["weights"]
    assert (
        client.post("/api/evaluation/compare", json={"ids": ["missing"]}).status_code
        == 400
    )


def test_fixed_judge(client, monkeypatch):
    # 使用模拟接口验证密钥隔离及真实判分协议，不读取本机环境中的密钥
    from backend.evaluation import fixed, primary, grading
    from backend import main

    monkeypatch.setattr(primary, "assess", grading.assess)
    seen = []

    async def fake(a, messages, tools, key):
        assert key == "only-for-test" and a["model"] == "deepseek-flash"
        assert not tools and a["base_url"] == "https://api.deepseek.com"
        seen.append(messages)
        if len(messages) == 1:
            return {"content": "OK"}, 1
        return {
            "content": '{"answer":4,"tool":4,"instruction":4,"uncertain":false,"why":"结果正确","process":"调用calculate正确"}'
        }, 1

    monkeypatch.setattr(fixed, "remote", fake)
    post = client.post
    state = lambda: client.get("/api/state").json()
    post("/api/judge/clear")
    assert not state()["judge"]["configured"]
    data = {"api_key": "only-for-test"}
    assert (
        post("/api/judge/test", json=data).is_success
        and not state()["judge"]["configured"]
    )
    assert (
        post(
            "/api/judge/save", json={**data, "base_url": "https://example.invalid"}
        ).status_code
        == 422
    )
    assert post("/api/judge/save", json=data).is_success
    assert "only-for-test" not in str(state())
    assert all(a["id"] != fixed.ID for a in state()["agents"])
    # 同款或别名只影响前端提示，裁判身份及连接保持固定
    assert fixed.target(
        fixed.ID, ["DEEPSEEK-FLASH", "deepseek-v4-flash"]
    ) == fixed.target(fixed.ID, [])
    old = fixed.target(fixed.ID, [])
    agent = post(
        "/api/agents", json={"name": "测试计算", "tools": ["calculate"]}
    ).json()
    body = {
        "agents": [agent["id"]],
        "cases": [{"prompt": "calculate 3+4", "expected": "7"}],
    }
    assert post("/api/batch", json={**body, "judge_id": agent["id"]}).status_code == 400
    group = post("/api/batch", json=body).json()
    time.sleep(0.5)
    assert len(seen) == 1
    url = f"/api/results/{group}/review"
    assert post(url).status_code == 400
    assert post(url + "?force=true&judge_id=" + fixed.ID).is_success
    time.sleep(0.4)
    result = client.get(url).json()
    assert result["done"] == 1 and result["model"] == fixed.MODEL
    assert len(seen) == 2 and "only-for-test" not in str(seen)
    post("/api/judge/clear")
    assert not main.referee.valid_cloud(old, [])
    assert post(url + "?force=true&judge_id=" + fixed.ID).status_code == 400


def test_same_model_separate_keys(client, monkeypatch):
    # 用模拟请求核对两段调用的凭据，不能发生真实扣费
    from backend import runner, connections
    from backend.evaluation import fixed, primary, grading

    seen = []

    async def answer(agent, messages, tools):
        seen.append(("答题", connections.credentials(agent)))
        return {"content": "7"}, 1

    async def judge(agent, messages, tools, key):
        seen.append(("裁判", key))
        assert "参评别名" not in str(messages)
        return {
            "content": '{"answer":4,"tool":0,"instruction":4,"uncertain":false,"why":"正确回答","process":"未调用工具"}'
        }, 1

    monkeypatch.setattr(primary, "assess", grading.assess)
    monkeypatch.setattr(runner, "remote", answer)
    monkeypatch.setattr(fixed, "remote", judge)
    agent = client.post(
        "/api/agents",
        json={
            "name": "参评别名",
            "model": fixed.MODEL,
            "provider": "DeepSeek",
            "api_key": "entrant-test",
        },
    ).json()
    batch = client.post(
        "/api/batch",
        json={
            "agents": [agent["id"]],
            "judge_id": fixed.ID,
            "cases": [{"prompt": "计算3+4", "expected": "7"}],
        },
    )
    assert batch.is_success
    url = "/api/results/" + batch.json() + "/review"
    for _ in range(40):
        if client.get(url).json().get("done") == 1:
            break
        time.sleep(0.05)
    assert client.get(url).json()["done"] == 1
    assert seen == [("答题", "entrant-test"), ("裁判", "fixture")]


def test_remove_dataset_snapshot(client):
    # 过期选择或混入别组题目必须整组拒绝，删除后仍能读取历史运行
    before = client.get("/api/state").json()
    suite = before["cases"][0]["suite"]
    ids = [x["id"] for x in before["cases"] if x["suite"] == suite]
    other = next(x["id"] for x in before["cases"] if x["suite"] != suite)
    for stale in [ids[:-1], ids + [other], ids + ids]:
        res = client.post("/api/cases/delete-suite", json={"suite": suite, "ids": stale})
        assert res.status_code == 409
    assert client.get("/api/state").json()["cases"] == before["cases"]
    data = {"suite": suite, "ids": ids}
    assert client.post("/api/cases/delete-suite", json=data).json()["deleted"] == len(ids)
    after = client.get("/api/state").json()
    assert after["cases"] == [c for c in before["cases"] if c["suite"] != suite]
    assert after["runs"] == before["runs"]


def test_delete_selected_and_all_cases(client):
    # 题目和整组共用同一个事务，跨组、过期、重复确认都不能导致部分删除
    from backend import main

    url = "/api/cases/delete-selection"
    groups = {}
    for row in main.db.rows("cases"):
        groups.setdefault(row["suite"], []).append(row["id"])
    targets = [{"suite": name, "ids": ids} for name, ids in groups.items()]
    one = dict(targets[0], ids=targets[0]["ids"][:1])
    for scope, selection in [
        ("all", targets[:-1]), ("groups", [targets[1], one]),
        ("questions", [one, targets[1]]), ("groups", [one, one]),
    ]:
        assert not client.post(url, json={"scope": scope, "groups": selection}).is_success
    assert len(main.db.rows("cases")) == 36
    assert client.post(url, json={"scope": "questions", "groups": [one]}).json() == {"deleted": 1}
    assert not main.db.get("cases", one["ids"][0])
    assert client.post(url, json={"scope": "all", "groups": targets}).status_code == 409
    targets[0]["ids"].pop(0)
    assert client.post(url, json={"scope": "groups", "groups": targets[:2]}).is_success
    assert client.post(url, json={"scope": "all", "groups": targets[2:]}).is_success
    assert not main.db.rows("cases")
    assert main.db.rows("runs")


def test_permanent_result_removal(client):
    # 检查库内实际记录，不能仅凭结果列表消失判断成功
    from backend import main

    db = main.db
    original = db.rows("runs")[0]
    row = dict(original, id="example", batch="remove-me", source="评测", position=1, status="执行中")
    db.put("runs", row)
    db.put("removed_results", {"id": "remove-me"})
    db.put("batch_names", {"id": "remove-me", "name": "示例"})
    url = "/api/results/remove-me/delete?confirm=true&count="
    assert client.post(url+"1").status_code == 409
    db.put("runs", dict(row, status="完成"))
    assert client.post(url+"2").status_code == 409
    assert db.get("runs","example")
    assert client.post(url+"1").is_success
    assert db.get("runs", original["id"]) == original
    assert not db.get("runs","example")
    assert not db.get("removed_results","remove-me")
    assert not db.get("batch_names","remove-me")
    db.put("bench", {"id":"example","jobs":[{}],"status":"完成"})
    assert client.post("/api/results/task-example/delete?confirm=true&count=1").is_success
    assert not db.get("bench","example")


def test_bulk_result_atomic(client):
    # 任何一条还在执行、数量不符或找不到，其他已选批次也必须保留
    from backend import main

    db = main.db
    original = db.rows("runs")[0]
    for key in ("a","b","c"):
        db.put("runs", dict(original,id=key,batch=key,position=1,source="评测",status="完成"))
    db.put("bench", {"id":"z","jobs":[{}],"status":"运行中"})
    url = "/api/results/delete-selected"
    for items in [{"a":1,"b":2},{"a":1,"missing":1},{"a":1,"task-z":1}]:
        assert client.post(url,json={"confirm":True,"items":items}).status_code==409
        assert db.get("runs","a")
    db.put("bench", {"id":"z","jobs":[{}],"status":"完成"})
    result = client.post(url,json={"confirm":True,"items":{"a":1,"b":1,"task-z":1}})
    assert result.json()=={"deleted":3}
    assert not db.get("runs","a") and not db.get("runs","b") and not db.get("bench","z")
    assert db.get("runs","c")


def test_writer_role(client,monkeypatch):
    # 出题与判分使用不同的模拟凭据，密钥不随状态或题目返回
    import json
    from backend import writer

    monkeypatch.setattr(writer,"_key","")
    keys=[]
    async def simulate(agent,messages,tools,key):
        assert not tools and agent["provider"]=="DeepSeek"
        keys.append(key)
        guide=messages[0]["content"]
        if "审核员" in guide:
            text=[{"id":1,"ok":True,"reason":"结果正确"}]
        else:
            text=[dict(prompt="请计算三加四，仅输出数字",expected="7",mode="数值",aspect="常规任务",focus="加法",keypoint="结果等于七",requirement="只输出数字")]
        return {"content":json.dumps(text,ensure_ascii=False)},8
    monkeypatch.setattr(writer,"remote",simulate)
    state=client.get("/api/state").json()
    assert state["defaultWriter"]==writer.ID and not state["writer"]["configured"]
    assert all(a["id"]!=writer.ID for a in state["agents"])
    assert client.post("/api/writer/test",json={"api_key":"test-only"}).is_success
    assert not writer.status()["configured"]
    assert client.post("/api/writer/save",json={"api_key":"author-only"}).is_success
    assert "author-only" not in client.get("/api/state").text
    body=dict(agent=writer.ID,goal="生成加法练习题",count=1,suite="模拟")
    assert client.post("/api/cases/generate",json=body).json()[0]["expected"]=="7"
    result=client.post("/api/cases/scenarios",json=dict(body,aspects=["常规任务"]))
    assert not result.json()["warning"] and keys==["test-only"]+["author-only"]*3
    assert client.post("/api/writer/clear",json={}).is_success
    assert client.post("/api/cases/generate",json=body).status_code==400
    assert client.get("/api/state").json()["judge"]["configured"]
    other=client.post("/api/agents",json={"name":"替代出题","provider":"DeepSeek","model":"example"}).json()
    assert client.post("/api/writer/default",params={"agent":other["id"]}).is_success
    assert client.get("/api/state").json()["defaultWriter"]==other["id"]

def test_key_restart_and_clear(client, isolated_vault):
    # 只重建连接缓存，模拟应用退出后由凭据库恢复配置。
    from backend import main, connections
    from backend.evaluation import fixed
    from backend import writer

    data = dict(name="持久化测试", provider="DeepSeek", model="demo", api_key="agent-fixture")
    saved = client.post("/api/agents", json=data).json()
    for role in ("judge", "writer"):
        assert client.post(f"/api/{role}/save", json={"api_key": role+"-fixture"}).is_success
    connections.restore_keys([saved])
    fixed.restore_key()
    writer.restore_key()
    assert connections.credentials(saved) == "agent-fixture"
    assert fixed._key == "judge-fixture" and writer._key == "writer-fixture"
    assert "-fixture" not in client.get("/api/state").text
    # 无效输入也不能回显请求中的凭据。
    bad = client.post("/api/agents", json={**data,"tools":["不存在"]})
    assert bad.status_code == 422 and "agent-fixture" not in bad.text
    assert client.post("/api/agents/"+saved["id"]+"/clear").is_success
    for role in ("judge","writer"):
        assert client.post(f"/api/{role}/clear").is_success
    assert not isolated_vault
    connections.restore_keys([saved])
    assert not connections.credentials(saved)
