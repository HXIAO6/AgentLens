"""页面只提交已发现的会话编号，不能用接口指定任意日志路径。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pathlib import Path
from .hub import Hub
from .catalog import usable
from ..analysis import clean


class Start(BaseModel):
    session: str
    recent: bool = False
    directory: str = ""
    label: str = Field(default="", max_length=60)


def routes(hub):
    api = APIRouter(prefix="/api/observe")

    @api.get("/sessions")
    def sources():
        # 一次发现所有来源，单个索引异常不会影响其他智能体
        return hub.registry.list(hub.store.rows("observation_index"), hub.root)

    def running():
        return {h.active["id"]: h for h in [hub, *hub.peers.values()] if h.active}

    def fetch(item, offset):
        # 按最近一百条切页，兼容早期整条保存的记录
        saved = hub.store.get("observation", item["id"])
        if not saved:
            return None
        if not item.get("paged"):
            saved["events"] = list(reversed(saved["events"]))[offset : offset + 100][
                ::-1
            ]
            return saved
        stop = max(0, item["count"] - offset)
        start = max(0, stop - 100)
        events = []
        for i in range(start // 100, (stop + 99) // 100):
            part = hub.store.get("observation_page", item["id"] + "-" + str(i))
            if part:
                events.extend(e for e in part["events"] if start < e["id"] <= stop)
        return {**item, "events": events}

    @api.get("/state")
    def state(key: str = "", version: str = "", page: int = 1, part: int = 1):
        with hub.lock:
            pool = running()
            history = sorted(
                hub.store.rows("observation_index"), key=lambda r: -r["started"]
            )
            selected = (
                key or next(iter(pool), "") or (history[0]["id"] if history else "")
            )
            item = next((r for r in history if r["id"] == selected), None)
            target = pool.get(selected)
            active = selected if target else next(iter(pool), "")
            past = [r for r in history if r["id"] not in pool]
            current = [
                dict(r, state=pool[r["id"]].state) for r in history if r["id"] in pool
            ]
            size = (
                (item["count"] if item.get("paged") else min(600, item["count"]))
                if item
                else 0
            )
            pages = max(1, (size + 99) // 100)
            part = min(max(1, part), pages)
            page = min(max(1, page), max(1, (len(past) + 7) // 8))
            tag = f"{selected}-{item['count']}-{item['total']}-{part}" if item else ""
            result = dict(
                active=active,
                current=current,
                history=current + past[(page - 1) * 8 : page * 8],
                page=page,
                pages=pages,
                part=part,
                totalPast=len(past),
                state=target.state if target else "停止",
                error=target.error if target else "",
                version=tag,
            )
            if tag != version or not tag:
                result["run"] = fetch(item, (part - 1) * 100) if item else None
            return result

    @api.post("/start")
    def start(body: Start):
        with hub.lock:
            pool = running()
            if any(h.active["session"] == body.session for h in pool.values()):
                raise HTTPException(409, "该会话已在采集")
            try:
                if ":" in body.session and not body.directory.strip():
                    raise ValueError("请先选择观测目录")
                root = (
                    Path(body.directory.strip()) if body.directory.strip() else hub.root
                )
                if not usable(root, hub.root):
                    raise HTTPException(
                        400,
                        "请使用具体的本机项目文件夹，排除盘符、主目录、隐藏或链接目录",
                    )
                # 同一会话只有一个采集线程，自定义目录与默认项目都执行相同的白名单策略
                target = (
                    hub
                    if not hub.active and root == hub.root
                    else Hub(hub.store, root, hub.discover, hub.registry)
                )
                key = target.start(body.session, body.recent, clean(body.label))
                if target is not hub:
                    hub.peers[key] = target
                    target.run()
                return key
            except ValueError as e:
                raise HTTPException(400, str(e))
            except OSError:
                raise HTTPException(400, "请确认项目和会话可读")

    @api.post("/control/{op}")
    def control(op: Literal["pause", "resume", "stop"], key: str = ""):
        with hub.lock:
            pool = running()
            target = (
                pool.get(key)
                if key
                else next(iter(pool.values()), None)
                if len(pool) == 1
                else None
            )
            if not target:
                raise HTTPException(409, "请先选择活动会话")
            identity = target.active["id"]
            try:
                target.control(op)
            except ValueError as e:
                raise HTTPException(409, str(e))
            if op == "stop" and target is not hub:
                hub.peers.pop(identity)
                target.close()
            return True

    @api.post("/clear")
    def clear(keys: list[str]):
        # 先整批检查，再清理指定的已结束历史，不接触原始会话文件
        with hub.lock:
            if not 1 <= len(keys) <= 100:
                raise HTTPException(400, "请选择要清理的历史")
            items = [hub.store.get("observation_index", k) for k in set(keys)]
            if any(not r or r["id"] in running() for r in items):
                raise HTTPException(409, "请只选择已结束的历史")
            for r in items:
                if r.get("paged"):
                    for i in range((r["count"] + 99) // 100):
                        hub.store.remove("observation_page", r["id"] + "-" + str(i))
                for table in ("observation", "observation_index"):
                    hub.store.remove(table, r["id"])
            return len(items)

    return api
