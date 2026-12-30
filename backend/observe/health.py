"""从当前观测的有限事件窗口计算健康状态。只读分析，不执行或阻止任何工具。"""

import time
from statistics import median

# 未观测到进展不代表模型已经卡死。等待工具和正常结束不按重复调用处理。
SILENCE = 300
BURST = 30000


def analyze(rows, now, since=0):
    """保留最近一个任务，遇到暂停、恢复或新任务时清空旧证据。"""
    segment = []
    for e in rows:
        if e["kind"] == "system":
            if e["title"] != "建立工作区基线":
                segment.clear()
            continue
        if e["kind"] == "task" and e["title"] == "任务开始":
            segment.clear()
        segment.append(e)
    alerts, trace, recent, failures, reads = [], [], [], [], []
    waiting, groups, durations = {}, {}, {}
    previous = last = None
    ended = started = False
    changes = 0

    def add(code, title, why, tip, items):
        # 同一轮连续触发仅展示一次，后续独立事件使用新编号。
        alerts.append(
            dict(
                code=code,
                title=title,
                why=why,
                tip=tip,
                ids=[e["id"] for e in items],
                ts=items[-1]["ts"],
            )
        )

    for e in segment:
        kind, ts = e["kind"], e["ts"]
        if kind == "file":
            changes += 1
            recent.clear()
            continue
        if kind == "task":
            started = e["title"] == "任务开始"
            ended = not started
            last = e
            if e.get("alert"):
                add(
                    "error",
                    "任务执行失败",
                    "客户端报告任务异常结束",
                    "请检查客户端的错误提示",
                    [e],
                )
            continue
        if ended:
            continue
        last = e
        if kind == "tool":
            sig = e.get("signature")
            name = e.get("tool", e["title"])
            action = (
                "写入"
                if e.get("fileMode") == "write"
                else "读取"
                if e.get("fileMode") == "read"
                else "等待"
                if name in ("wait", "write_stdin", "sleep")
                else "其他工具"
            )
            # 相同请求只发本次片段内的序号，不暴露参数指纹。
            step = dict(
                id=e["id"],
                action=action,
                group=groups.setdefault(sig, len(groups) + 1) if sig else None,
                result="未见返回",
            )
            trace.append(step)
            waiting[e["key"]] = (e, step)
            if not sig or action in ("等待", "写入") or "等待" in e.get("action", ""):
                recent.clear()
                continue
            recent = [r for r in recent[-6:] if 0 <= ts - r["ts"] <= 120] + [e]
            seq = [r["signature"] for r in recent]
            if (
                len(seq) >= 4
                and len(set(seq[-4:])) == 1
                and (len(seq) == 4 or seq[-5] != sig)
            ):
                add(
                    "repeat",
                    "重复调用",
                    "两分钟内连续 4 次相同请求，未见文件变化",
                    "核对是否在按计划轮询，否则可让智能体换个方案",
                    recent[-4:],
                )
            if (
                len(seq) >= 6
                and seq[-2] != sig
                and seq[-6:] == seq[-2:] * 3
                and (len(seq) == 6 or seq[-7] != sig)
            ):
                add(
                    "loop",
                    "疑似陷入循环",
                    "两种请求交替出现 3 轮，未见文件变化",
                    "检查是否有新结果，必要时暂停并明确下一步",
                    recent[-6:],
                )
        elif kind == "result" and e.get("key") in waiting:
            call, step = waiting.pop(e["key"])
            # 保留毫秒精度，短调用不能四舍五入成零秒。
            elapsed = max(0, round(ts - call["ts"], 3))
            step["seconds"] = elapsed
            bad = bool(e.get("alert") or e.get("code") not in (None, 0))
            step["result"] = (
                "异常返回"
                if bad
                else "成功"
                if e.get("code") == 0 or e["title"] == "已完成"
                else "状态未知"
            )
            if bad:
                failures.append(e)
                if len(failures) == 3:
                    add(
                        "fail",
                        "连续异常返回",
                        "连续 3 次调用返回异常",
                        "先检查退出码和参数，再决定是否继续",
                        failures,
                    )
            else:
                failures.clear()
            times = durations.setdefault(call["title"], [])
            if (
                elapsed >= 30
                and len(times) >= 3
                and elapsed > 4 * max(1, median(times[-10:]))
                and step["action"] != "等待"
            ):
                add(
                    "slow",
                    "调用明显变慢",
                    f"用时 {elapsed} 秒，超过近期同类调用中位数的 4 倍",
                    "检查外部依赖或等待条件",
                    [call, e],
                )
            times.append(elapsed)
        elif kind == "usage" and e.get("total") is not None:
            inc = e.get("increment")
            if inc:
                total, cache = inc["total"], inc.get("cached")
            elif previous and ts >= previous["ts"] and e["total"] >= previous["total"]:
                total = e["total"] - previous["total"]
                cache = (
                    e["cached"] - previous["cached"]
                    if e.get("cached") is not None
                    and previous.get("cached") is not None
                    else None
                )
            else:
                previous = e
                continue
            fresh = total - cache if cache is not None and 0 <= cache <= total else None
            # 不将跨长时间的累计差额误算作一分钟突增。
            short = bool(inc or (previous and ts - previous["ts"] <= 60))
            reads.append(
                dict(
                    id=e["id"],
                    ts=ts,
                    total=total,
                    fresh=fresh,
                    short=short,
                    start=ts if inc else previous["ts"],
                )
            )
            previous = e
            if fresh is None or not short:
                continue
            block = [
                r
                for r in reads
                if r["start"] >= ts - 60 and r["short"] and r["fresh"] is not None
            ]
            amount = sum(r["fresh"] for r in block)
            typical = [
                r["fresh"]
                for r in reads[-11:-1]
                if r["fresh"] is not None and r["short"]
            ]
            if (
                amount >= BURST
                or (
                    len(typical) >= 4 and fresh >= 20000 and fresh > 4 * median(typical)
                )
            ) and not any(a["code"] == "burst" and ts - a["ts"] < 60 for a in alerts):
                add(
                    "burst",
                    "Token 用量突增",
                    f"最近一分钟上报约 {amount:,} 个非缓存 Token",
                    "查看长输入和重复请求，Token 数不能直接折算费用",
                    block[-6:],
                )
    # 单轮总耗用也要关注，持续小额增加不会触发单分钟阈值。
    known = [r for r in reads if r["fresh"] is not None]
    total_fresh = 0
    for r in known:
        total_fresh += r["fresh"]
        if total_fresh >= 100000:
            add(
                "budget",
                "本轮累计用量较高",
                "已观测到至少 10 万非缓存 Token",
                "核对长上下文和重复尝试，实际费用以账单为准",
                [r],
            )
            break
    idle = max(0, int(now - max(last["ts"], since))) if last else 0
    # 没有任务开始或正在等待的请求，不能仅凭静默推断停滞。
    active = not ended and bool(started or waiting)
    if active and idle >= SILENCE:
        add(
            "idle",
            "长时间没有新事件",
            f"{idle // 60} 分钟未见工具、用量或任务更新",
            "检查是否等待审批、长任务或客户端断连",
            [last],
        )
    elif active and waiting:
        first = next(iter(waiting.values()))[0]
        if now - max(first["ts"], since) >= SILENCE:
            add(
                "pending",
                "工具长时间未返回",
                "至少 5 分钟未匹配到返回事件",
                "确认工具是否仍在运行或日志缺失",
                [first],
            )
    latest = {a["code"]: a for a in alerts}
    # 返回近期证据，已结束任务不继续计时。
    return dict(
        status="本轮已结束"
        if ended
        else "执行中"
        if active
        else "等待任务"
        if not last
        else "观测中",
        idle=idle if active else None,
        calls=len(trace),
        pending=0 if ended else len(waiting),
        changes=changes,
        total=sum(r["total"] for r in reads) if reads else None,
        fresh=sum(r["fresh"] for r in reads)
        if reads and all(r["fresh"] is not None for r in reads)
        else None,
        alerts=sorted(latest.values(), key=lambda a: a["ts"], reverse=True),
        trace=trace[-30:],
        usage=[{k: r[k] for k in ("id", "total", "fresh")} for r in reads[-8:]],
        first=segment[0]["id"] if segment else 0,
        last=segment[-1]["id"] if segment else 0,
    )


def reports(hub, selected=None):
    # 按会话加锁复制，分析和云端请求均不会阻塞日志采集。
    with hub.lock:
        pool = [hub, *hub.peers.values()]
    for target in pool:
        with target.lock:
            a = target.active
            if (
                not a
                or (selected and a["id"] != selected)
                or target.state != "采集中"
                or target.error
            ):
                continue
            rows = list(target.queue)
            info = dict(id=a["id"], provider=a["providerName"], since=a["started"])
        yield info, analyze(rows, time.time(), info["since"])
