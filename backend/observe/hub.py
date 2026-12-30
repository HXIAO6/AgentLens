"""观测生命周期。读取与比对在后台线程串行进行，页面连接数不影响采集。"""

import threading
import time
import uuid
from collections import deque
from pathlib import Path

from .connectors import default_registry
from .correlation import correlate, link
from .desktop import sessions
from .files import changes, snapshot

ROOT = Path(__file__).resolve().parents[2]


class Hub:
    def __init__(self, store, root=ROOT, discover=sessions, registry=None):
        self.store = store
        self.root = root
        self.discover = discover
        self.registry = registry or default_registry(discover)
        self.lock = threading.RLock()
        self.active = None
        self.state = "停止"
        self.error = ""
        self.finished = threading.Event()
        self.files = {}
        self.queue = deque(maxlen=600)
        self.dirty = {}
        self.peers = {}
        # 轮转重读时，按请求和返回分别去重。一个任务结束后仍保留近期编号。
        self.recent = {}

    def start(self, sid, backfill=False, label="", *, bound=None):
        with self.lock:
            if self.active:
                raise ValueError("请先停止当前观测")
            # 每条观测拥有独立来源与游标，存储和关联逻辑无需知道日志格式
            # 被动对比只接收匹配任务的一轮事件，不扫描用户工作区或默认项目。
            self.events_only = bound is not None
            self.source, self.tail = bound or self.registry.open(
                sid, self.root, backfill
            )
            self.files = {} if self.events_only else snapshot(self.root, {})
            self.known = set(self.files)
            self.queue.clear()
            self.recent.clear()
            self.active = dict(
                id=uuid.uuid4().hex,
                session=sid,
                provider=self.source.key,
                providerName=self.source.name,
                label=label.strip() or self.root.name,
                directory="" if self.events_only else str(self.root),
                eventsOnly=self.events_only,
                paged=True,
                started=time.time(),
                count=0,
                total=None,
                events=[],
            )
            self.state = "采集中"
            self.error = ""
            self.record(
                dict(
                    kind="system",
                    title="已关联对比任务" if self.events_only else "建立工作区基线",
                    ts=time.time(),
                    note="只采集本轮工具与用量，不扫描目录"
                    if self.events_only
                    else f"已索引 {len(self.files)} 份源码文件，文件差异从此刻开始",
                )
            )
            self.save()
            return self.active["id"]

    def record(self, row):
        # 内存只保留关联窗口。每一百个事件分块持久化，跨页关联后更新前一块
        self.active["count"] += 1
        row["id"] = self.active["count"]
        # 仅日志模式没有授权的目录，不能把平台根目录当作外部客户端边界。
        correlate(row, self.queue, None if self.active.get("eventsOnly") else self.root)
        page = (row["id"] - 1) // 100
        self.dirty.setdefault(page, []).append(row)
        if len(self.dirty[page]) == 100:
            self.store.put(
                "observation_page",
                {"id": self.active["id"] + "-" + str(page), "events": self.dirty[page]},
            )
            self.dirty.pop(page - 1, None)
        # 只保留项目中存在的路径或明确的补丁目标，减少将 e.ts 等表达式识别为文件
        if (
            row["kind"] == "tool"
            and not row.get("fileMode")
            and row.get("action")
            not in (
                "应用补丁",
                "创建源码文件",
            )
        ):
            row["refs"] = [p for p in row["refs"] if "/" in p or p in self.known]

    def save(self):
        a = self.active
        for page, events in self.dirty.items():
            self.store.put(
                "observation_page", {"id": a["id"] + "-" + str(page), "events": events}
            )
        a["events"] = []
        a["tracked"] = len(self.files)
        self.store.put("observation", a)
        # 索引单独保存，历史列表无需加载所有文件差异
        self.store.put(
            "observation_index", {k: v for k, v in a.items() if k != "events"}
        )

    def tick(self, scan=True):
        with self.lock:
            if self.state != "采集中":
                return
            before = self.active["count"]
            rows = self.tail.read()
            for row in rows:
                if row["kind"] in ("tool", "result") and row.get("key"):
                    identity = (row["kind"], row["key"], row["ts"])
                    if identity in self.recent:
                        continue
                    self.recent[identity] = True
                    if len(self.recent) > 4096:
                        self.recent.pop(next(iter(self.recent)))
                # 将单步数据累加，保留原增量供首步、跨任务和暂停后准确分时。
                if row.get("increment"):
                    step = row.pop("stepId", None)
                    stamp = ("usage", step or row["ts"], row["ts"])
                    if stamp in self.recent:
                        continue
                    self.recent[stamp] = True
                    if len(self.recent) > 4096:
                        self.recent.pop(next(iter(self.recent)))
                    sums = self.active.setdefault(
                        "usageSums", dict(total=0, input=0, output=0, cached=0)
                    )
                    for k in list(sums):
                        if k not in row["increment"]:
                            del sums[k]
                        else:
                            sums[k] += row["increment"][k]
                    row.update(sums)
                if row["kind"] == "usage" and "total" in row:
                    if self.active["total"] == row["total"]:
                        continue
                    self.active["total"] = row["total"]
                self.record(row)
            # 日志轻量轮询，文件扫描单独限频。写入事件到达时提前检查一次
            if not getattr(self, "events_only", False) and (
                scan or any(row.get("fileMode") == "write" for row in rows)
            ):
                latest = snapshot(self.root, self.files)
                for change in changes(self.files, latest):
                    link(change, self.queue)
                    self.record(change)
                self.files = latest
                self.known = set(latest)
            if before != self.active["count"] or rows or self.error:
                self.save()
            self.error = ""

    def control(self, op):
        with self.lock:
            if not self.active:
                raise ValueError("没有活动的观测")
            if op == "pause" and self.state == "采集中":
                self.state = "暂停"
                self.files = {}
                title = "已暂停采集"
            elif op == "resume" and self.state == "暂停":
                # 重新建立基线，不补采暂停期间的日志和文件
                self.files = snapshot(self.root, {})
                self.tail = self.source.open(self.tail.path, False)
                # 恢复后是新的观测区间，允许客户端重用调用编号。
                self.recent.clear()
                self.state = "采集中"
                title = "恢复采集，已跳过暂停期间的变化"
            elif op == "stop":
                self.state = "停止"
                self.active["ended"] = time.time()
                title = "观测结束"
            else:
                raise ValueError("当前状态不支持这个操作")
            self.record(dict(ts=time.time(), kind="system", title=title))
            self.save()
            if op == "stop":
                self.active = None
                self.files = {}
                self.queue.clear()
                self.dirty.clear()
                self.tail = None
                self.error = ""

    def loop(self):
        next_scan = 0
        while not self.finished.wait(0.25):
            try:
                scan = time.monotonic() >= next_scan
                self.tick(scan)
                if scan:
                    next_scan = time.monotonic() + 0.65
            except Exception as err:
                self.error = "采集暂时异常，正在重试 · " + type(err).__name__

    def run(self):
        self.finished.clear()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def close(self):
        for peer in list(self.peers.values()):
            peer.close()
        self.finished.set()
        # 对比任务由统一监听器推进，没有独立采集线程。
        if hasattr(self, "thread"):
            self.thread.join()
        if self.active:
            self.control("stop")
