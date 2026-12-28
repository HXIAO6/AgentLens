"""外部执行器只上报事件，不接收控制命令。默认不保存终端命令、文件内容或模型推理。"""

import os
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from .models import fresh, uid, Agent, Case
from .analysis import analyze, clean
from .research import INSTRUCTIONS, Research, research
from .ollama import discover


class Feed(BaseModel):
    source: Literal["Codex", "dsh"]
    records: list[dict] = Field(max_length=2000)
    label: str = Field(default="外部任务", max_length=160)
    key: str = ""
    final: bool = False


def adapt(r, records):
    # 只处理公开的工具及最终状态事件，按调用编号配对，避免将开始和结束计为两次
    pending = r.setdefault("pending", {})

    def add(kind, name, value, status="ok", entry=""):
        if len(r["events"]) >= 1000:
            raise HTTPException(400, "每条轨迹最多 1000 步")
        r["events"].append(
            clean(
                dict(
                    type=kind,
                    name=str(name)[:100],
                    input=str(entry)[:160],
                    output=str(value)[:600],
                    status=status,
                    ms=0,
                )
            )
        )

    for obj in records:
        t = obj.get("type", "")
        if not isinstance(t, str):
            continue
        if r["source"] == "Codex":
            if t in ("item.started", "item.completed"):
                item = obj.get("item") or {}
                kind = item.get("type")
                if kind not in (
                    "command_execution",
                    "file_change",
                    "mcp_tool_call",
                    "web_search",
                    "collab_tool_call",
                    "dynamic_tool_call",
                ):
                    continue
                key = str(item.get("id", ""))[:80]
                name = item.get("tool") or kind
                if t == "item.started":
                    pending[key] = str(name)[:100]
                else:
                    pending.pop(key, None)
                    bad = (
                        item.get("status") in ("failed", "error", "declined")
                        or item.get("exit_code") not in (None, 0)
                        or bool(item.get("error"))
                    )
                    add(
                        "工具",
                        name,
                        "失败" if bad else "已结束",
                        "error" if bad else "ok",
                        key,
                    )
            elif t in (
                "turn.started",
                "turn.completed",
                "turn.failed",
                "thread.started",
                "error",
            ):
                bad = t in ("turn.failed", "error")
                add("任务", t, "外部事件", "error" if bad else "ok")
                if t == "turn.completed":
                    usage = obj.get("usage") or {}
                    if all(
                        type(usage.get(k)) is int and usage[k] >= 0
                        for k in ("input_tokens", "output_tokens")
                    ):
                        r["tokens"] = (
                            (r.get("tokens") or 0)
                            + usage["input_tokens"]
                            + usage["output_tokens"]
                        )
                    r["ended"] = "完成"
                elif t == "turn.failed":
                    r["ended"] = "失败"
                elif t == "turn.started":
                    r["ended"] = ""
        else:
            d = obj.get("data") or {}
            if t == "tool/call":
                pending[str(d.get("callId", ""))[:80]] = str(d.get("name", "工具"))[
                    :100
                ]
            elif t == "tool/result":
                m = d.get("message") or {}
                key = str(m.get("toolCallId", m.get("callId", "")))[:80]
                bad = bool(m.get("isError") or d.get("error"))
                add(
                    "工具",
                    pending.pop(key, None) or m.get("toolName", "工具"),
                    "失败" if bad else "已结束",
                    "error" if bad else "ok",
                    key,
                )
            elif t in ("turn/start", "turn/end"):
                reason = d.get("reason", "")
                add("任务", t, reason)
                r["ended"] = (
                    ("完成" if reason == "completed" else "失败")
                    if t == "turn/end"
                    else ""
                )
    r["active"] = "、".join(list(pending.values())[:4])[:180]


def bridge(runner, service):
    api = APIRouter()
    db = runner.store

    @api.post("/api/research")
    async def start(job: Research):
        if (
            job.query
            and job.engine == "Brave"
            and not os.getenv("BRAVE_SEARCH_API_KEY")
        ):
            raise HTTPException(
                400,
                "未配置 BRAVE_SEARCH_API_KEY，请使用 Crossref 或重启前配置网页搜索密钥",
            )
        if not job.content and not job.query.strip():
            raise HTTPException(400, "请提供文件或检索词")
        if job.model not in [m["name"] for m in (await discover())["models"]]:
            raise HTTPException(400, "未检测到所选本机模型")
        if (
            len(runner.jobs) >= 300
            or sum(k.startswith("doc-") for k in runner.jobs) >= 3
        ):
            raise HTTPException(429, "已有任务等待，请稍后重试")
        a = Agent(
            name="资料助手",
            system=INSTRUCTIONS,
            budget=26000,
            provider="Ollama",
            model=job.model,
            timeout=300,
            tools=["calculate", "mean", "median", "maximum"],
        ).model_dump()
        a.update(id="research", version=1)
        r = fresh(
            a, Case(prompt=clean(job.prompt)).model_dump(), uid(), service.rules()
        )
        r.update(
            id="doc-" + uid(),
            source="资料任务",
            filename=clean(job.filename),
            query=clean(job.query),
            engine=job.engine,
        )
        runner.submit(r, research(r, job, runner))
        return r["id"]

    @api.post("/api/feed")
    async def feed(f: Feed):
        if f.key:
            r = db.get("runs", f.key)
            if (
                not r
                or not r.get("external")
                or r["source"] != f.source
                or r["status"] != "执行中"
            ):
                raise HTTPException(409, "外部任务不存在或已关闭")
        else:
            a = dict(
                id=f.source,
                version=1,
                name=f.source + " 外部执行器",
                provider=f.source,
                model="未报告",
                tools=[],
            )
            r = fresh(
                a, Case(prompt=clean(f.label)).model_dump(), uid(), service.rules()
            )
            r.update(source=f.source, status="执行中", external=True)
        try:
            adapt(r, f.records)
        except (AttributeError, TypeError, ValueError):
            raise HTTPException(400, "事件字段结构错误")
        if not f.final and len(r["pending"]) > 100:
            raise HTTPException(400, "未结束的工具调用过多")
        if f.final:
            if not r["events"] and not r["pending"]:
                raise HTTPException(400, "没有识别到工具或回合事件")
            r["status"] = r.get("ended") or "中断"
            r["active"] = ""
            r["answer"] = "仅采集外部事件元数据，不保存命令正文和回答。"
        analyze(r, r["rules"])
        db.put("runs", r)
        return r["id"]

    return api
