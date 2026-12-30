"""读取公开事件字段，向观测台输出同一种事件结构。忽略回答正文、推理和工具返回正文。"""

import json
import math
import re
import time
from datetime import datetime


def timestamp(value):
    if isinstance(value, str) and not value.isdigit():
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    number = float(value) if value is not None else time.time()
    if not math.isfinite(number) or not 0 <= number < 1e15:
        raise ValueError("时间无效")
    return number / 1000 if number > 1e11 else number


def event(kind, at, key="", name="", args="", status=None):
    ts = timestamp(at)
    if kind in ("start", "end"):
        return dict(
            kind="task", title="任务开始" if kind == "start" else "任务结束", ts=ts
        )
    if not key:
        return
    base = dict(ts=ts, key=str(key)[:160])
    if kind == "call":
        tool = re.sub(r"[^\w.:-]", "", str(name or ""))[:90] or "工具调用"
        raw = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
        # 仅在内存中提取意图，Hub 在存储之前移除 raw
        return dict(base, kind="tool", title=tool, tool=tool, raw=raw[:100000])
    if kind == "result":
        # 工具失败不等价于命令退出码。保留真实状态，不推断返回内容
        title = {
            "error": "调用失败",
            "incomplete": "未完成",
            "completed": "已完成",
            "denied": "被拒绝",
            "failed": "调用失败",
        }.get(status, "已返回")
        row = dict(base, kind="result", title=title, code=None)
        if status in ("error", "incomplete", "denied", "failed"):
            row["alert"] = "工具" + title
        return row


def dsh(obj):
    t = obj.get("type")
    data = obj.get("data") or {}
    at = obj.get("time")
    # DSH 每步用量是增量，inputTokens 不含命中的缓存；不读取回复与推理正文。
    if t == "assistant/message" and isinstance(data.get("usage"), dict):
        usage = data["usage"]
        total, inp, out, cached = (
            usage.get(k)
            for k in ("totalTokens", "inputTokens", "outputTokens", "cacheReadTokens")
        )
        if type(total) is not int or not 0 < total <= 10**12:
            return None
        counts = {"total": total}
        if all(type(n) is int and n >= 0 for n in (inp, out, cached)):
            if total == inp + out + cached:
                counts.update(input=inp + cached, output=out, cached=cached)
            elif total == inp + out and cached <= inp:
                counts.update(input=inp, output=out, cached=cached)
        return dict(
            kind="usage",
            ts=timestamp(at),
            title="单步用量",
            increment=counts,
            stepId=f"{data.get('turn')}/{data.get('step')}"
            if all(type(data.get(k)) is int for k in ("turn", "step"))
            else None,
        )
    if t == "tool/call":
        return event(
            "call", at, data.get("callId"), data.get("name"), data.get("arguments")
        )
    if t == "tool/result":
        message = data.get("message") or {}
        error = message.get("isError")
        return event(
            "result",
            at,
            message.get("toolCallId"),
            status="error" if error else "completed" if error is False else None,
        )
    if t in ("turn/start", "turn/end"):
        return event(t.split("/")[1], at)


def workbuddy(obj):
    t = obj.get("type")
    at = obj.get("timestamp")
    if t == "function_call":
        return event(
            "call", at, obj.get("callId"), obj.get("name"), obj.get("arguments")
        )
    if t == "function_call_result":
        return event("result", at, obj.get("callId"), status=obj.get("status"))
    if t == "message" and obj.get("role") == "user":
        return event("start", at)
    if t == "acp-terminal-state":
        # 任务可以在首次调用前失败。保留终止事件供采集器收尾，只公开固定分类。
        end = event("end", at)
        if obj.get("stopReason") == "error":
            error = obj.get("error")
            message = error.get("message") if isinstance(error, dict) else error
            end["alert"] = (
                "客户端额度已用尽"
                if "额度已用尽" in str(message)
                else "客户端报告任务失败"
            )
        return end


def mapped(config):
    # 字段映射只支持点分路径，不运行配置中的脚本
    fields = config.get("fields", {})
    kinds = config.get("events", {})

    def decode(row):
        def get(field):
            value = row
            for part in fields.get(field, field).split("."):
                if not isinstance(value, dict):
                    return None
                value = value.get(part)
            return value

        kind = kinds.get(get("type"), get("type"))
        return event(
            kind,
            get("timestamp"),
            get("id"),
            get("name"),
            get("arguments"),
            get("status"),
        )

    return decode


def hooks(row):
    # 兼容逐行记录的标准工具钩子，不接管审批和执行
    kind = {
        "PreToolUse": "call",
        "PostToolUse": "result",
        "PostToolUseFailure": "result",
        "UserPromptSubmit": "start",
        "Stop": "end",
    }.get(row.get("hook_event_name"))
    if kind:
        return event(
            kind,
            row.get("timestamp"),
            row.get("tool_use_id"),
            row.get("tool_name"),
            row.get("tool_input"),
            "error" if row.get("hook_event_name") == "PostToolUseFailure" else None,
        )


def otlp(row):
    # OTLP JSON 文件中的工具跨度在结束时到达，展开成时间线上的请求和返回
    rows = []
    for resource in row.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                attrs = {
                    a["key"]: a["value"].get("stringValue")
                    for a in span.get("attributes", [])
                }
                name = attrs.get("gen_ai.tool.name")
                if not name or not span.get("spanId"):
                    continue
                key = span.get("traceId", "") + ":" + span["spanId"]
                rows.append(
                    event("call", int(span["startTimeUnixNano"]) / 1e9, key, name)
                )
                status = (
                    "error"
                    if span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")
                    else None
                )
                rows.append(
                    event(
                        "result", int(span["endTimeUnixNano"]) / 1e9, key, status=status
                    )
                )
    return sorted(rows, key=lambda x: x["ts"])
