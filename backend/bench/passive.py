"""只在用户选中的客户端查找新提交的对比任务，不向客户端发指令。"""

from ..observe import desktop, events
from ..observe.hub import Hub
from ..observe.messages import normalized
from ..observe.streams import JsonStream
from .matching import CandidateIndex, fingerprint, message


class Round:
    """只解析匹配后的工具、状态和用量；后续用户消息标志本轮结束。"""

    def __init__(self, src, path, prompt, offset):
        self.src, self.prompt = src, prompt
        self.found = self.done = False
        self.buffer = []
        self.number = 0
        self.choice = None
        self.offset = offset
        self.stream = JsonStream(
            path, self.decode, src.compressed, full=True, stop_on_rotation=True
        )
        self.stream.offset = offset
        self.stream.align = bool(src.compressed and offset)

    def decode(self, obj):
        if self.done:
            return
        text = message(self.src, obj)
        if text is not None:
            if self.found:
                self.done = True
                return dict(
                    kind="task",
                    title="任务中止",
                    ts=events.timestamp(obj.get("timestamp") or obj.get("time")),
                )
            # Windows 剪贴板会转换换行；部分客户端把粘贴的换行替换为空格。
            self.number += 1
            # 复读候选时，必须同时匹配轮次、内容和原始时间。
            if (
                self.choice is None and normalized(text) == normalized(self.prompt)
            ) or (
                self.choice
                and self.choice.number == self.number
                and self.choice.proof == fingerprint(obj, text)
            ):
                self.found = True
                return events.event("start", obj.get("timestamp") or obj.get("time"))
            return
        if not self.found:
            return
        row = (self.src.decoder or desktop.decode)(obj)
        if row and row["kind"] == "task":
            self.done = True
            if row["title"] == "任务开始":
                row["title"] = "任务中止"
        return row

    def read(self):
        if self.buffer:
            values, self.buffer = self.buffer, []
            return values
        return self.stream.read() if not self.done else []


class Monitor:
    """单一来源只绑定一个轮次，候选与真实事件采集分离。"""

    def __init__(self, hub, source, prompt, goal=""):
        self.hub, self.src, self.prompt = hub, source, prompt
        self.peer = None
        self.options = []
        self.index = CandidateIndex(source, self.paths, prompt, goal)

    def paths(self):
        if self.src.log_paths:
            return self.src.log_paths()
        return self.src.scan([], self.hub.root)[1]

    def bind(self, job):
        self.options = []
        match = self.index.scan()
        if match:
            self.replay(job, *match)
        else:
            self.options = self.index.options(self.hub.root)

    def choose(self, job, token):
        self.options = []
        self.index.scan()
        for sid, box, item in self.index.entries():
            if item.token == token:
                self.replay(job, sid, box, item)
                job["association"] = item.reason
                return
        raise ValueError

    def replay(self, job, sid, box, item):
        # 重新扫描从监听起点开始的目标轮次，不写入相邻轮次。
        tail = Round(self.src, box.stream.path, self.prompt, box.offset)
        if tail.stream.identity != box.stream.identity:
            raise ValueError
        tail.choice = item
        while tail.stream.offset < box.stream.offset and not tail.found:
            before = tail.stream.offset
            tail.buffer = tail.read()
            if tail.stream.offset == before:
                break
        if not tail.found:
            raise ValueError
        self.attach(job, sid, tail)

    def attach(self, job, sid, tail):
        self.options = []
        peer = Hub(self.hub.store, self.hub.root, self.hub.discover, self.hub.registry)
        with self.hub.lock:
            oid = peer.start(
                sid,
                label="行为评估 · " + job["name"] + " · " + job["title"],
                bound=(self.src, tail),
            )
            self.hub.peers[oid] = peer
        self.peer = peer
        job.update(status="执行中", observation=oid)
        self.index.boxes.clear()

    def tick(self, job):
        if not self.peer:
            self.bind(job)
        if not self.peer:
            return
        peer = self.peer
        try:
            peer.tick(False)
        except InterruptedError:
            self.stop(job, "中断")
            job["error"] = "日志已更换，已停止关联以免混入其他任务"
            return
        if peer.tail.done:
            end = peer.queue[-1]
            self.stop(
                job,
                "完成"
                if end["title"] == "任务结束" and not end.get("alert")
                else "中断",
            )
            if end.get("alert"):
                job["error"] = end["alert"]

    def stop(self, job, status):
        if self.peer:
            with self.hub.lock:
                self.peer.control("stop")
                self.hub.peers.pop(job["observation"], None)
            self.peer = None
        job["status"] = status
