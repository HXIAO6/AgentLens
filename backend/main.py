"""只提供本机同源服务，写请求需要专用请求头。"""

import asyncio, json
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .bridge import bridge
from .observe.api import routes
from .observe.audit import audit_routes
from .observe.hub import Hub
from .bench.api import Bench
from . import abilities, scenarios, writer
from .desk import desk
from .evaluation.engine import apply_evaluation, evaluate
from .evaluation.api import routes as evaluation_routes
from .evaluation.adjudication import reference_issue, cloud_target
from .evaluation.primary import PrimaryJudge
from .evaluation import fixed
from .evaluation.results import routes as result_routes
from .models import Agent, Case, Batch, Trace, fresh, defaults, uid, now
from .reports import router
from .store import SQLStore
from .service import Service
from .catalog import TOOLS
from .extensions import restore, Definition, add, invoke_tool
from . import vault
from .connections import credentials, remember, forget, restore_keys, AGENT_KEYS, base_url, remote
from .datasets import Draft, generate, save_cases
from pydantic import BaseModel
import httpx, time
from .ollama import discover
from .runner import Runner, KEYS, secret, PROVIDERS
from .analysis import clean, analyze

db = SQLStore()
service = Service(db)
runner = Runner(db)
referee = PrimaryJudge(db, runner)
# 仅在页面明确选择会话后才开始观测
hub = Hub(db)
# 行为评估不持有模型执行器，只通过观测注册表读取用户指定的任务。
bench = Bench(hub)


@asynccontextmanager
async def life(app):
    # 先清除前一个实例的进程内注册表，避免测试数据库之间串入自定义工具
    restore(db)
    service.init()
    # 在恢复任务或启动观测前装载本机配置，不自动发起模型请求。
    restore_keys(db.rows("agents"))
    fixed.restore_key()
    writer.restore_key()
    # 允许测试或服务重启后再次调度本地裁判
    referee.closed = False
    bench.recover()
    hub.run()
    try:
        yield
    finally:
        await referee.close()
        await bench.close()
        await asyncio.to_thread(hub.close)
    for job in list(runner.jobs.values()):
        job.cancel()
    await asyncio.gather(*list(runner.jobs.values()), return_exceptions=True)


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)


@app.exception_handler(RequestValidationError)
async def safe_validation(request: Request, exc: RequestValidationError):
    # 表单校验失败时也不能让框架把包含密钥的原始输入返回浏览器。
    if request.url.path.startswith(("/api/agents", "/api/connection", "/api/key/", "/api/judge/", "/api/writer/")):
        return JSONResponse({"detail": "请检查模型配置和密钥格式"}, 422)
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def local(request: Request, call_next):
    if request.method != "GET":
        if request.headers.get("x-agentlens") != "1":
            return JSONResponse({"detail": "仅允许本机应用写入"}, 403)
        if (
            not request.headers.get("content-length", "0").isdigit()
            or int(request.headers.get("content-length", 0))
            > (23_000_000 if request.url.path == "/api/research" else 3_000_000)
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse({"detail": "请求超出大小限制"}, 413)
    res = await call_next(request)
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Cache-Control"] = "no-store"
    return res


def require(kind, key):
    row = db.get(kind, key)
    if not row:
        raise HTTPException(404, "记录不存在")
    return row


@app.get("/api/ollama")
async def local_models():
    return await discover()


@app.get("/api/state")
async def state():
    # 列表只传摘要，输入输出详情在点开时读取
    runs = []
    batches = {b["id"]: b["name"] for b in db.rows("batch_names")}
    for r in db.rows("runs"):
        calls = [e for e in r["events"] if e["type"] == "工具"]
        # 只在读取时合并补判；保留模型的最初输出与机器评分快照
        if (
            "position" in r or r.get("answerReview") or reference_issue(r["case"])
        ) and r["status"] == "完成":
            apply_evaluation(r)
        runs.append(
            {
                **{
                    k: r[k]
                    for k in (
                        "id",
                        "date",
                        "batch",
                        "source",
                        "status",
                        "passed",
                        "alerts",
                        "ms",
                        "tokens",
                    )
                },
                "assessment": (r.get("evaluation") or {}).get("label"),
                "manual": r.get("manual"),
                "batch_name": batches.get(r["batch"]) or r.get("batch_name", ""),
                "prompt": r["prompt"][:100],
                "agent": {
                    k: r["agent"][k]
                    for k in ("id", "name", "version", "model", "provider")
                },
                # 被动导入的事件没有本机计时，受管 CLI 有真实耗时
                "external": bool(r.get("external")),
                "calls": [e["name"] for e in calls],
                "target": r["case"]["tool"],
                "invalid": sum(e["status"] == "invalid" for e in calls),
            }
        )
    # 历史对象没有时间戳时用首个版本时间，未知时间放最后
    dates = {h["agentId"]: h["date"] for h in db.rows("history") if h["version"] == 1}
    agents = db.rows("agents")
    for a in agents:
        a["created"] = a.get("created") or dates.get(a["id"], "")
        try:
            a["configured"] = bool(credentials(a))
            a["ownKey"] = a["id"] in AGENT_KEYS
        except HTTPException:
            a["configured"] = False

    def newest(rows):
        return sorted(rows, key=lambda r: r.get("created", ""), reverse=True)

    extra = {t["id"]: t for t in db.rows("custom_tools")}
    return dict(
        runs=sorted(runs, key=lambda r: r["date"], reverse=True),
        agents=newest(agents),
        cases=newest(db.rows("cases")),
        # 浏览器可识别支持整组事务删除的服务版本
        suiteDelete=True,
        permanentDelete=True,
        tools=newest(
            [
                dict(
                    id=k,
                    title=t.title,
                    hint=t.hint,
                    sample=t.samples[0][0],
                    created=extra.get(k, {}).get("created", ""),
                    mode=extra.get(k, {}).get("mode", "内置"),
                )
                for k, t in TOOLS.items()
            ]
        ),
        rules=service.rules(),
        # 只向界面提供裁判状态，密钥不进入状态接口
        judge=fixed.status(),
        writer=writer.status(),
        defaultWriter=(db.get("settings","default_writer") or {}).get("agent",writer.ID),
        # 旧服务和非 Windows 客户端都不宣称已持久化。
        persistentKeys=vault.supported(),
        bulkResults=True,
        scenarioBuilder=True,
        resumeAudit=True,
        providers={k: bool(secret(k)) for k in PROVIDERS},
    )


@app.post("/api/agents")
async def save(a: Agent, key: str = ""):
    if key:
        require("agents", key)
    if a.provider in PROVIDERS:
        a.base_url = base_url(a.model_dump())
    else:
        a.base_url = ""
    # 凭据写入失败时不新增空卡片，也不把密钥放进配置快照。
    value = a.api_key.get_secret_value().strip()
    if value and (len(value) > 512 or any(not 33 <= ord(c) <= 126 for c in value)):
        raise HTTPException(400, "请检查密钥格式")
    return service.save_agent(a, key, before_save=lambda row: remember(row, value))


class Probe(Agent):
    id: str = ""
    name: str = "连通性测试"


@app.post("/api/connection")
async def probe(a: Probe):
    # 使用真实最小对话测试，任何失败均不返回密钥、目标错误正文或请求体
    data = a.model_dump()
    messages = [{"role": "user", "content": "只回答 OK"}]
    begin = time.monotonic()
    try:
        if a.provider == "Ollama":
            msg, _ = await runner.provider(data, messages, [])
        elif a.provider in PROVIDERS:
            key = credentials(data, a.api_key.get_secret_value().strip())
            msg, _ = await remote(data, messages, [], key)
        else:
            raise HTTPException(400, "请选择模型服务")
        if not str(msg.get("content") or "").strip():
            raise ValueError()
        return {"ms": round(1000 * (time.monotonic() - begin))}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            400,
            f"模型接口返回 HTTP {e.response.status_code}，请检查地址、密钥、模型名或额度",
        )
    except Exception:
        raise HTTPException(400, "无法建立对话，请检查地址、网络及协议")


# 只生成预览，用户确认保存后才进入个人题库
@app.get("/api/abilities")
async def abilities_catalog():
    return abilities.SKILLS


# 组卷菜单只传元数据，不暴露模拟服务内部记录
@app.get("/api/abilities/topics")
async def ability_topics():
    return abilities.catalog.topics()


@app.post("/api/abilities/preview")
async def preview_abilities(spec: abilities.Blueprint):
    return abilities.generate(spec)


# 智能构建走独立协议，保留旧版通用出题接口
def author(key: str):
    # 选用其它模型时只使用该模型已有的配置
    return writer.target() if key == writer.ID else require("agents", key)


@app.post("/api/writer/default")
async def choose_writer(agent: str):
    if agent != writer.ID and require("agents", agent)["provider"] == "离线":
        raise HTTPException(400, "离线工具无法出题")
    db.put("settings", {"id": "default_writer", "agent": agent})
    return True


@app.post("/api/cases/scenarios")
async def scenario_draft(spec: scenarios.Request):
    # 仅显式选择扩充时读取同名数据集，绝不将其余数据集混入请求
    existing = (
        [r for r in db.rows("cases") if r["suite"] == spec.source]
        if spec.source
        else []
    )
    return await scenarios.compose(spec, author(spec.agent), runner, existing)


@app.post("/api/cases/plan")
async def scenario_plan(spec: scenarios.Request):
    # 预览仅做本地计算，不消费模型额度
    from .composition import schedule, preview

    existing = (
        [r for r in db.rows("cases") if r["suite"] == spec.source]
        if spec.source
        else []
    )
    return preview(schedule(spec.aspects, spec.count, spec.profile or "均衡", existing))


class DraftReview(BaseModel):
    # 只收待审核的题目，不写库，不派发参评任务
    agent: str
    cases: list[Case]


@app.post("/api/cases/review-drafts")
async def review_drafts(body: DraftReview):
    if not 1 <= len(body.cases) <= 200 or any(not c.scenario for c in body.cases):
        raise HTTPException(400, "请选择 1 至 200 道场景题")
    return await scenarios.review_drafts(
        [c.model_dump() for c in body.cases], author(body.agent), runner
    )


@app.post("/api/cases/generate")
async def draft(d: Draft):
    return await generate(d, author(d.agent), runner)


@app.post("/api/cases/bulk")
async def bulk(items: list[Case]):
    # 防止扩充过程中重复点击、并发保存或手动编辑后混入换数字的重复题
    if any(c.scenario and c.scenario.difficulty for c in items):
        from .composition import Diversity

        suites = {c.suite for c in items}
        if len(suites) != 1 or not all(c.scenario for c in items):
            raise HTTPException(400, "请一次保存同一组场景题")
        old = [x for x in db.rows("cases") if x["suite"] in suites]
        if any(not x.get("scenario") for x in old):
            raise HTTPException(409, "该名称已用于另一类数据集，请修改名称")
        index = Diversity([x["prompt"] for x in old])
        for n, c in enumerate(items, 1):
            if not index.add(c.prompt):
                raise HTTPException(
                    409, f"选中题目中的第{n}题与已有题目高度相似，请调整或取消勾选"
                )
    return save_cases(db, items)


@app.post("/api/custom-tools")
async def custom(d: Definition):
    return add(db, d, now())


@app.post("/api/batch-name/{key}")
async def rename_batch(key: str, data: dict):
    # 批次标识保持不变，避免同名实验混合
    name = str(data.get("name") or "").strip()
    if (
        not name
        or len(name) > 80
        or not any(r["batch"] == key for r in db.rows("runs"))
    ):
        raise HTTPException(400, "请核对批次与名称")
    db.put("batch_names", {"id": key, "name": clean(name)})


@app.get("/api/history/{key}")
async def history(key: str):
    return [a for a in db.rows("history") if a["agentId"] == key]


@app.post("/api/cases")
async def case(c: Case):
    return save_cases(db, [c])


class SuiteDeletion(BaseModel):
    # 同名数据集可能在另一标签页被追加题目，因此还要核对题目编号
    suite: str
    ids: list[str]


@app.post("/api/cases/delete-suite")
async def delete_suite(request: SuiteDeletion):
    keys = set(request.ids)
    if len(keys) != len(request.ids) or not db.remove_suite(request.suite, keys):
        raise HTTPException(409, "数据集已变化，请刷新后重新确认")
    return {"deleted": len(keys)}


class CaseDeletion(BaseModel):
    # 列表仅允许当前组，卡片按整组核对，全部删除还需核对组数
    scope: str
    groups: list[SuiteDeletion]


@app.post("/api/cases/delete-selection")
async def delete_selection(request: CaseDeletion):
    groups = {item.suite: set(item.ids) for item in request.groups}
    if len(groups) != len(request.groups) or any(
        len(groups[item.suite]) != len(item.ids) for item in request.groups
    ):
        raise HTTPException(400, "删除范围重复")
    if not db.remove_cases(groups, request.scope):
        raise HTTPException(409, "数据集已变化，请刷新后重新确认")
    return {"deleted": sum(map(len, groups.values()))}


@app.post("/api/delete/{kind}/{key}")
async def delete(kind: str, key: str):
    if kind not in ("agents", "cases") or (
        kind == "agents" and len(db.rows(kind)) <= 1
    ):
        raise HTTPException(400, "至少保留一个智能体")
    if kind == "agents":
        forget(key)
        # 替代模型已移除时，恢复专用默认值
        if (db.get("settings", "default_writer") or {}).get("agent") == key:
            db.remove("settings", "default_writer")
    db.remove(kind, key)


@app.post("/api/agents/{key}/clear")
async def clear_agent_key(key: str):
    # 只清除这一张卡片保存的凭据，不影响其他模型。
    require("agents", key)
    forget(key)
    return {"cleared": True}


@app.post("/api/key/{provider}")
async def key(provider: str, data: dict):
    # 旧版服务商配置也要绑定地址，状态接口只返回是否可用
    if provider not in PROVIDERS or not isinstance(data.get("key"), str):
        raise HTTPException(400, "配置无效")
    value = data["key"].strip()
    vault.save("provider/" + provider, PROVIDERS[provider][0], value)
    KEYS[provider] = value


@app.post("/api/tools/{tool}")
async def test_tool(tool: str, data: dict):
    value, status = await invoke_tool(tool, data.get("value"), list(TOOLS))
    return {"value": clean(value), "status": status}


@app.post("/api/batch")
async def batch(b: Batch):
    # 场景评测统一模型输入，普通数据集沿用各智能体配置
    prepare=scenarios.setup if any(c.scenario for c in b.cases) else abilities.standardize
    agents = prepare(
        b.cases, [require("agents", key) for key in b.agents]
    )
    # 只有明确确认云端裁判的请求才发送评测信息
    cloud = cloud_target(db, b.judge_id, {a["model"] for a in agents})
    # 仅允许已发现的本地工具模型，不主动下载模型或改用远程服务
    if any(a["provider"] == "Ollama" for a in agents):
        models = await discover()
        if not models["connected"]:
            raise HTTPException(400, "请启动本机 Ollama 后重试")
        if any(
            a["provider"] == "Ollama"
            and a["model"] not in [m["name"] for m in models["models"]]
            for a in agents
        ):
            raise HTTPException(400, "所选模型不可用，请刷新本地模型列表")
    for a in agents:
        if (
            a["provider"] in PROVIDERS
            and not credentials(a)
            and not base_url(a).startswith("http://")
        ):
            raise HTTPException(400, "请编辑智能体并填写 API 密钥")
    # 异步模型发现完成后再判断容量，避免并发提交越过队列上限
    if len(runner.jobs) + len(b.cases) * len(agents) > 900:
        raise HTTPException(400, "队列已满，请稍后再试")
    group = uid()
    label = clean(b.name.strip()) or (
        ("模型对比" if len(agents) > 1 else agents[0]["name"])
        + " · "
        + b.cases[0].suite
        + " · "
        + now()[5:19].replace("T", " ")
    )
    # 所有参评模型先完成作答，避免裁判与被测模型争抢本机资源
    remaining = len(agents) * len(b.cases)

    def completed(job):
        nonlocal remaining
        remaining -= 1
        if (
            cloud is not None
            and not remaining
            and not job.cancelled()
            and not getattr(referee, "closed", False)
        ):
            referee.start(group, cloud)

    for a in agents:
        for position, c in enumerate(b.cases, 1):
            # 纯文本题始终关闭工具，避免混合组卷改变同一道题的运行条件
            target = {**a, "tools": []} if c.probe and not c.probe.route else a
            # 每道题独立下发本场景的工具描述
            if c.probe and c.probe.design:
                target = dict(a, tools=c.probe.design.tools)
            record = fresh(target, clean(c.model_dump()), group, service.rules())
            record.update(weights=b.weights.model_dump(), position=position)
            # 跟随运行快照保存来源，重命名批次不会改变归类
            # 每一条新评测均须等裁判评分，不能先展示按规则算出的临时排名
            record["aiRequired"]=True
            record["custom_dataset"] = b.custom_dataset
            record["scoring"] = b.scoring or (
                "fixed" if "weights" in b.model_fields_set else "adaptive"
            )
            record["batch_name"] = label
            runner.submit(record)
            runner.jobs[record["id"]].add_done_callback(completed)
    return group


@app.get("/api/run/{key}")
async def detail(key: str):
    row = require("runs", key)
    if "position" in row or row.get("answerReview") or reference_issue(row["case"]):
        row["initialEvaluation"] = row.get("evaluation")
        apply_evaluation(row)
    # 旧数据只预览，保留原有验收结果
    if not row.get("evaluation") and row["status"] not in ("执行中", "排队中"):
        row["evaluation"] = evaluate(row)
        row["preview"] = True
    # 对旧版资料报告回看时加上范围提示，原始模型响应仍保留在事件里
    if (
        row.get("report")
        and row.get("filename")
        and not any(e["name"] == "核对引用页码" for e in row["events"])
    ):
        from .research import check_pages

        answer = check_pages(row["answer"], row["events"][0]["output"])
        row["report"] = row["report"].replace(row["answer"], answer)
        row["answer"] = answer
    return row


@app.get("/api/live/{key}")
async def stream(key: str):
    # 断线重连后从最新快照继续，不触发重新执行
    async def events():
        while True:
            r = require("runs", key)
            yield "data: " + json.dumps(r) + "\n\n"
            if r["status"] not in ("排队中", "执行中"):
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/cancel/{key}")
async def cancel(key: str):
    if key in runner.jobs:
        runner.jobs[key].cancel()
    else:
        r = require("runs", key)
        if r.get("external") and r["status"] == "执行中":
            r.update(status="中断", active="")
            db.put("runs", r)


@app.post("/api/rules")
async def rules(data: dict[str, int]):
    if data.keys() != defaults().keys() or not all(
        0 <= n <= 10000000 for n in data.values()
    ):
        raise HTTPException(400, "阈值应为非负整数")
    db.put("settings", dict(id="rules", values=data))


@app.post("/api/inspect/{key}")
async def inspect(key: str, data: dict):
    r = require("runs", key)
    if key in runner.jobs:
        raise HTTPException(409, "请等待任务完成")
    # 保存之前的判断，原始轨迹不受重算影响
    r.setdefault("reviews", []).append(
        dict(date=now(), passed=r["passed"], rules=r["rules"], alerts=r["alerts"])
    )
    if type(data.get("passed")) is bool:
        r["manual"] = r["passed"] = data["passed"]
    analyze(r, service.rules())
    # 明确执行重算时才为旧记录保存评分快照
    apply_evaluation(r)
    db.put("runs", r)


@app.post("/api/import")
async def ingest(items: list[Trace]):
    if not 1 <= len(items) <= 100:
        raise HTTPException(400, "一次导入 1 至 100 条")
    for t in items:
        service.ingest(t)


app.include_router(fixed.router)
app.include_router(writer.router)
app.include_router(result_routes(db, referee))
app.include_router(bench.routes())
app.include_router(routes(hub))
# 云端审计只由用户显式确认的独立接口触发。
app.include_router(audit_routes(db,hub))
app.include_router(desk(runner, service))
app.include_router(bridge(runner, service))
app.include_router(evaluation_routes(db, service))
app.include_router(router(db))
app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "frontend" / "dist-next",
        html=True,
        check_dir=False,
    ),
)
