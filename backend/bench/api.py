"""同题观测：只接收用户自行发出的任务，不操作桌面，云端分析需单独确认。"""

import asyncio
import sqlite3
import threading
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..analysis import clean
from ..models import now, uid
from ..observe.messages import BUILTINS
from ..observe.streams import zstd
from .passive import Monitor


class Compare(BaseModel):
    # 拒绝旧前端的派发参数，不能将其误当成用户同意监听。
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=60)
    goal: str = Field(min_length=1, max_length=4000)
    targets: list[str] = Field(default_factory=list, max_length=3)
    history: list[str] = Field(default_factory=list, max_length=6)
    confirmed: bool = False
    readonly: bool = False
    offline: bool = False


class Bench:
    def __init__(self, hub):
        self.hub, self.db = hub, hub.store
        self.worker = None
        self.active = ""
        self.lock = threading.RLock()
        self.monitors = {}

    def options(self):
        # 仅列出有用户消息解析器的来源，不打开任意客户端的聊天文件。
        return [
            dict(
                id=k,
                name=s.name,
                enabled=bool(s.detected and (not s.compressed or zstd)),
            )
            for k, s in self.hub.registry.sources.items()
            if k in BUILTINS or s.message_reader
        ]

    def save(self, b):
        self.db.put("bench", b)

    def finish(self, b, status):
        for j in b["jobs"]:
            if j["status"] in ("等待", "执行中", "盲评中"):
                if j.get("id") in self.monitors:
                    self.monitors[j["id"]].stop(j, status)
                else:
                    j["status"] = status
        b.update(status=status, ended=now())
        self.save(b)
        self.active = ""
        self.monitors.clear()

    def recover(self):
        # 重启必须由用户重新授权，不在后台续读其他会话。
        for b in self.db.rows("bench"):
            if b["status"] == "运行中":
                self.finish(b, "中断")

    def stop(self, key):
        with self.lock:
            if not self.active or self.active != key:
                raise HTTPException(409, "本次观测已结束")
            self.finish(self.db.get("bench", key), "已停止")

    async def close(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
        with self.lock:
            if self.active:
                self.stop(self.active)

    def tick(self):
        with self.lock:
            if not self.active:
                return
            b = self.db.get("bench", self.active)
            before = [dict(j) for j in b["jobs"]]
            if time.time() >= b["expires"]:
                self.finish(b, "已到期")
                return
            for j in b["jobs"]:
                if j["status"] not in ("等待", "执行中"):
                    continue
                m = self.monitors[j["id"]]
                try:
                    m.tick(j)
                    if j["status"] in ("等待", "执行中", "完成"):
                        j.pop("error", None)
                except (
                    OSError,
                    sqlite3.Error,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                ):
                    j["error"] = "暂时读不到会话，正在重试"
            if all(j["status"] not in ("等待", "执行中") for j in b["jobs"]):
                self.finish(
                    b,
                    "完成"
                    if all(j["status"] == "完成" for j in b["jobs"])
                    else "有异常",
                )
            elif before != b["jobs"]:
                self.save(b)

    async def listen(self, key):
        while key == self.active:
            try:
                await asyncio.to_thread(self.tick)
            except Exception:  # noqa: BLE001 - 解码器异常时停止本轮，不能无限监听。
                with self.lock:
                    if key == self.active:
                        self.finish(self.db.get("bench", key), "中断")
                return
            await asyncio.sleep(1.5)

    def create(self, body):
        with self.lock:
            if self.active:
                raise HTTPException(409, "请先结束当前对比")
            goal = body.goal.strip().replace("\r\n", "\n")
            if not goal or clean(goal) != goal:
                raise HTTPException(400, "请填写任务，并去掉密钥或密码")
            if bool(body.targets) == bool(body.history):
                raise HTTPException(400, "请选择自动观测或历史对比")
            ids = body.targets or body.history
            if len(set(ids)) != len(ids) or len(ids) < 2:
                raise HTTPException(400, "请至少选择两个不同的对象")
            key = uid()
            name = clean(body.name.strip()) or goal.splitlines()[0][:45]
            rules = (" 只读，不修改文件。" if body.readonly else "") + (
                " 仅限本地，不访问外网。" if body.offline else ""
            )
            b = dict(
                id=key,
                passive=True,
                name=name,
                goal=goal,
                created=now(),
                jobs=[],
                readonly=body.readonly,
                offline=body.offline,
                status="完成",
                expires=time.time() + 3600,
            )
            if body.targets:
                if not body.confirmed:
                    raise HTTPException(400, "请确认仅检查所选客户端的新消息")
                options = {o["id"]: o for o in self.options() if o["enabled"]}
                if set(ids) - options.keys():
                    raise HTTPException(400, "所选客户端未检测到，请先打开客户端")
                b["prompt"] = f"【任务对比 {key}】\n{goal}" + rules
                pending = {}
                for k in ids:
                    job = dict(
                        id=uid(),
                        name=options[k]["name"],
                        title=name,
                        target=k,
                        status="等待",
                    )
                    try:
                        pending[job["id"]] = Monitor(
                            self.hub, self.hub.registry.sources[k], b["prompt"], goal
                        )
                    except (
                        OSError,
                        sqlite3.Error,
                        ValueError,
                        KeyError,
                        TypeError,
                        AttributeError,
                    ) as exc:
                        raise HTTPException(409, "客户端索引暂不可用，请重试") from exc
                    b["jobs"].append(job)
                b["status"] = "运行中"
                self.save(b)
                self.active, self.monitors = key, pending
            else:
                # 手选历史不重新扫描客户端，只关联已有观测编号。
                for oid in ids:
                    item = self.db.get("observation_index", oid)
                    if not item or not item.get("ended"):
                        raise HTTPException(409, "请仅选择已结束的观测")
                    b["jobs"].append(
                        dict(
                            id=uid(),
                            name=item.get("providerName", "智能体"),
                            title=item.get("label", ""),
                            target=oid,
                            status="完成",
                            observation=oid,
                        )
                    )
                self.save(b)
            return key

    def detail(self, key):
        b = self.db.get("bench", key)
        if not b:
            raise HTTPException(404, "找不到该对比")
        if b.get("passive"):
            for job in b["jobs"]:
                oid = job.get("observation")
                if not oid:
                    # 选择列表只在监听期间临时提供，不写进历史记录。
                    monitor = self.monitors.get(job["id"])
                    if monitor and monitor.options:
                        job["candidates"] = monitor.options
                    continue
                meta = self.db.get("observation_index", oid)
                if not meta:
                    job["error"] = "源观测已删除，无法计算指标"
                    continue
                if meta.get("paged"):
                    pages = [
                        self.db.get("observation_page", f"{oid}-{i}")
                        for i in range((meta["count"] + 99) // 100)
                    ]
                    rows = [
                        r
                        for page in pages
                        if page
                        for r in page["events"]
                        if r["id"] <= meta["count"]
                    ]
                else:
                    rows = (self.db.get("observation", oid) or {}).get("events", [])
                if len(rows) != meta["count"]:
                    job["error"] = "事件记录不完整"
                    continue
                # 对比页复用观测台分析逻辑，文件差异正文只在原观测台按需查看。
                job["events"] = [
                    {k: v for k, v in e.items() if k != "diff"} for e in rows
                ]
        return b

    def routes(self):
        router = APIRouter(prefix="/api/bench")

        @router.get("")
        def index():
            past = sorted(
                (r for r in self.db.rows("observation_index") if r.get("ended")),
                key=lambda r: -r["started"],
            )
            return dict(
                passive=True,
                active=self.active,
                targets=self.options(),
                history=[
                    {
                        k: r.get(k)
                        for k in ("id", "label", "providerName", "started", "count")
                    }
                    for r in past
                ],
            )

        @router.get("/{key}")
        def get(key: str):
            return self.detail(key)

        @router.post("")
        async def start(body: Compare):
            key = await asyncio.to_thread(self.create, body)
            if body.targets:
                self.worker = asyncio.create_task(self.listen(key))
            return key

        @router.get("/{key}/candidates/{job_id}")
        def candidates(key: str, job_id: str):
            # 手选入口只列出本来源本次监听内的请求，不接受用户输入路径。
            with self.lock:
                m = self.monitors.get(job_id)
                if (
                    key != self.active
                    or not m
                    or m.peer
                    or time.time() >= self.db.get("bench", key)["expires"]
                ):
                    raise HTTPException(409, "监听已结束或会话已关联")
                try:
                    m.index.scan()
                    return m.index.options(self.hub.root, manual=True)
                except (OSError, ValueError, sqlite3.Error):
                    raise HTTPException(409, "读取失败，请刷新会话列表") from None

        @router.post("/{key}/associate/{job_id}/{token}")
        def associate(key: str, job_id: str, token: str):
            # 只接受当前对比中已识别的候选项，禁止传入任意路径。
            with self.lock:
                if key != self.active or job_id not in self.monitors:
                    raise HTTPException(409, "监听已结束")
                b = self.db.get("bench", key)
                if time.time() >= b["expires"]:
                    raise HTTPException(409, "监听已到期")
                job = next(j for j in b["jobs"] if j["id"] == job_id)
                if job["status"] != "等待":
                    raise HTTPException(409, "该智能体已经关联或停止")
                try:
                    self.monitors[job_id].choose(job, token)
                except (ValueError, OSError, sqlite3.Error):
                    raise HTTPException(409, "候选会话已变化，请重新选择") from None
                self.save(b)
                return True

        @router.post("/{key}/stop")
        def stop(key: str):
            self.stop(key)
            return True

        # 仅在用户主动分析时调用云端，监听流程不依赖模型。
        from .strategy import register

        register(router, self)
        return router
