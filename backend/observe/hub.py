"""观测生命周期。读取与比对在后台线程串行进行，页面连接数不影响采集。"""

import threading
import time
import uuid
from collections import deque
from pathlib import Path

from .correlation import correlate, link
from .desktop import sessions
from .connectors import default_registry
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

    def start(self, sid, backfill=False, label=""):
        with self.lock:
            if self.active:
                raise ValueError("请先停止当前观测")
            # 每条观测拥有独立来源与游标，存储和关联逻辑无需知道日志格式
            self.source, self.tail = self.registry.open(sid, self.root, backfill)
            self.files = snapshot(self.root, {})
            self.known = set(self.files)
            self.queue.clear()
            self.active = dict(
                id=uuid.uuid4().hex,
                session=sid,
                provider=self.source.key,
                providerName=self.source.name,
                label=label.strip() or self.root.name,
                directory=str(self.root),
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
                    title="建立工作区基线",
                    ts=time.time(),
                    note=f"已索引 {len(self.files)} 份源码文件，文件差异从此刻开始",
                )
            )
            self.save()
            return self.active["id"]

    def record(self, row):
        # 内存只保留关联窗口。每一百个事件分块持久化，跨页关联后更新前一块
        self.active["count"] += 1
        row["id"] = self.active["count"]
        correlate(row, self.queue, self.root)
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
                if row["kind"] == "usage":
                    self.active["total"] = row["total"]
                else:
                    self.record(row)
            # 日志轻量轮询，文件扫描单独限频。写入事件到达时提前检查一次
            if scan or any(row.get("fileMode") == "write" for row in rows):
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
        self.thread.join()
        if self.active:
            self.control("stop")
