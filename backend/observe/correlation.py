"""以调用编号配对。工具请求中出现的文件名仅用于推断，不能证明写入者身份。"""

from .safety import inspect_call
from .signals import signals


def correlate(row, history, root=None):
    if row["kind"] == "tool":
        raw = row.pop("raw")
        # 不存命令全文。仅列出在项目中已知的工具意图
        row.update(inspect_call(raw, history, row, root))
        # 风险只表示请求意图，重复读取另计为行为线索。文件变化或换任务会切断连续计数。
        signals(raw, row, root)
        if (
            row.get("signature")
            and not row.get("alert")
            and row.get("fileMode") != "write"
        ):
            previous = []
            for item in reversed(history):
                if item["kind"] in ("file", "task", "system"):
                    break
                if item["kind"] == "tool":
                    if item.get("signature") != row["signature"]:
                        break
                    previous.append(item)
                    if len(previous) == 3:
                        if row.get("ts", 0) - item.get("ts", 0) <= 120:
                            row["alert"] = "两分钟内连续四次相同请求，检查是否重复执行"
                        break
        # 某些桌面端会在写盘之后才刷新工具日志，允许补上刚错过的关联
        for recent in reversed(history):
            if (
                recent["kind"] == "file"
                and "key" not in recent
                and abs(row["ts"] - recent["ts"]) <= 2
            ):
                link(recent, [row])
    elif row["kind"] == "result":
        parent = next(
            (
                e
                for e in reversed(history)
                if e.get("key") == row["key"] and e["kind"] == "tool"
            ),
            None,
        )
        if parent:
            row.update(
                elapsed=max(0, round(1000 * (row["ts"] - parent["ts"]))),
                tool=parent["title"],
            )
        if row["code"] not in (None, 0):
            row["alert"] = "命令返回非零退出码，请核对执行结果"
    history.append(row)
    return row


def link(file, events):
    # 允许文件系统与日志写入有短暂乱序；没有路径证据时不归因
    for e in reversed(events):
        if e["kind"] != "tool" or not -2 <= file["ts"] - e["ts"] <= 30:
            continue
        # 回读验证不应被当成写入来源
        if e.get("fileMode") == "read":
            continue
        if file["path"] in e.get("refs", []):
            file.update(key=e["key"], relation="路径与时间吻合", tool=e["title"])
            return
    file["relation"] = "来源未知"
