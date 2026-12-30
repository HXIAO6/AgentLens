"""Codex 会话适配器。只读取被选中的会话，绝不执行日志中的内容。"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

HOME = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")) / "sessions"
ID = re.compile(r"([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\.jsonl$", re.IGNORECASE)


def sessions(home=HOME):
    # 发现只使用文件名与修改时间；不扫描其他聊天内容
    found = {}
    for p in home.glob("*/*/*/rollout-*.jsonl"):
        match = ID.search(p.name)
        try:
            if (
                match
                and p.is_file()
                and not p.is_symlink()
                and p.resolve().is_relative_to(home.resolve())
            ):
                found[match[1]] = (p, p.stat().st_mtime)
        except OSError:
            continue
    return found


def recent_offset(path):
    # 显式选择回填时只取当前轮，限制回读量；默认从末尾开始
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - 4_000_000))
        if f.tell():
            f.readline()
        offset = f.tell()
        for raw in f:
            if b"task_started" in raw:
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                if (
                    obj.get("type") == "event_msg"
                    and obj["payload"].get("type") == "task_started"
                ):
                    offset = f.tell() - len(raw)
        return offset


def decode(obj):
    data = obj.get("payload") or {}
    kind = data.get("type")
    at = datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00")).timestamp()
    base = dict(ts=at)
    if obj.get("type") == "event_msg":
        if kind in ("task_started", "task_complete", "turn_aborted", "task_aborted"):
            return dict(
                base,
                kind="task",
                title={"task_started": "任务开始", "task_complete": "任务结束"}.get(
                    kind, "任务中止"
                ),
            )
        if kind == "token_count":
            total = ((data.get("info") or {}).get("total_token_usage") or {}).get(
                "total_tokens"
            )
            if isinstance(total, int):
                # 保存客户端公开的累计读数，缓存命中已包含在输入中。
                info = data["info"]
                usage = info["total_token_usage"]
                fields = {
                    "input": usage.get("input_tokens"),
                    "output": usage.get("output_tokens"),
                    "cached": usage.get("cached_input_tokens"),
                    "window": info.get("model_context_window"),
                    "context": (info.get("last_token_usage") or {}).get("total_tokens"),
                }
                return dict(
                    base,
                    kind="usage",
                    title="用量更新",
                    total=total,
                    **{k: v for k, v in fields.items() if type(v) is int and v >= 0},
                )
        if kind == "context_compacted":
            return dict(base, kind="usage", title="上下文压缩", compact=True)
        return
    if obj.get("type") != "response_item":
        return
    key = str(data.get("call_id", ""))[:96]
    if not key:
        return
    if kind in ("function_call", "custom_tool_call"):
        # 外层 exec 可包装多个工具。嵌套名称只代表请求中出现的接口
        raw = str(data.get("input") or data.get("arguments") or "")[:100000]
        name = re.sub(r"[^a-zA-Z0-9_.-]", "", str(data.get("name", "")))[:90]
        inner = list(
            dict.fromkeys(re.findall(r"\btools\.([a-zA-Z0-9_]{2,80})\s*\(", raw))
        )[:5]
        return dict(
            base,
            kind="tool",
            key=key,
            tool=name,
            title=" + ".join(inner) or name,
            raw=raw,
        )
    if kind in ("function_call_output", "custom_tool_call_output"):
        # 仅取外层结构化返回的退出码，避免将测试用例里的文本误作执行状态
        out = str(data.get("output", ""))
        m = re.search(
            r'Process exited with code (-?\d+)|"exit_code"\s*:\s*(-?\d+)', out[:320]
        )
        code = int(m[1] or m[2]) if m else None
        return dict(
            base,
            kind="result",
            key=key,
            code=code,
            title=f"退出码 {code}" if code is not None else "已返回",
        )


class Tail:
    def __init__(self, path, offset):
        self.path = path
        self.offset = offset
        self.skip = False

    def read(self):
        # 不完整行留到下次读取，超大行跳过；轮转时重置游标
        if self.path.stat().st_size < self.offset:
            self.offset = 0
        rows = []
        with self.path.open("rb") as f:
            f.seek(self.offset)
            for _ in range(500):
                raw = f.readline(4_000_000)
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    if len(raw) < 4_000_000:
                        break
                    self.offset = f.tell()
                    self.skip = True
                    continue
                self.offset = f.tell()
                if self.skip:
                    self.skip = False
                    continue
                try:
                    row = decode(json.loads(raw))
                    if row:
                        rows.append(row)
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                    continue
        return rows
