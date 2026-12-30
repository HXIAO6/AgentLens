"""只在用户选中的客户端查找新提交的对比任务，不向客户端发指令。"""

from ..observe import desktop, events
from ..observe.hub import Hub
from ..observe.streams import JsonStream


def user_text(key, obj):
    # 仅接受明确的用户事件，避免工具输出、助手回复或标题复述误触发。
    kind = obj.get("type")
    if key == "codex":
        payload = obj.get("payload") or {}
        if kind != "event_msg" or payload.get("type") != "user_message":
            return None
        value = payload.get("message")
    elif key == "dsh" and kind == "user/message":
        # DSH 的插件和环境说明也以用户消息写入。仅人工输入能匹配或终止本轮。
        data = obj.get("data") or {}
        source = data.get("source")
        origin = source.get("kind") if isinstance(source, dict) else source
        if origin not in (None, "user"):
            return None
        value = data.get("content")
    elif key == "workbuddy" and kind == "message" and obj.get("role") == "user":
        value = obj.get("content")
    else:
        return None
    if isinstance(value, list):
        value = "".join(str(v.get("text", "")) for v in value if isinstance(v, dict))
    return value if isinstance(value, str) else ""


class Round:
    """只解析匹配后的工具、状态和用量；后续用户消息标志本轮结束。"""

    def __init__(self, src, path, prompt, offset):
        self.src, self.prompt = src, prompt
        self.found = self.done = False
        self.buffer = []
        self.stream = JsonStream(
            path, self.decode, src.compressed, full=True, stop_on_rotation=True
        )
        self.stream.offset = offset
        self.stream.align = bool(src.compressed and offset)

    def decode(self, obj):
        if self.done:
            return
        text = user_text(self.src.key, obj)
        if text is not None:
            if self.found:
                self.done = True
                return dict(
                    kind="task",
                    title="任务中止",
                    ts=events.timestamp(obj.get("timestamp") or obj.get("time")),
                )
            # Windows 剪贴板会转换换行；部分客户端把粘贴的换行替换为空格。
            if " ".join(text.split()) == " ".join(self.prompt.split()):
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
    """每个来源只绑定一个任务；只记录起点之后且有完整标记的事件。"""

    def __init__(self, hub, source, prompt):
        self.hub, self.src, self.prompt = hub, source, prompt
        self.peer = None
        self.tails = {}
        self.start = {
            sid: (p.stat().st_size, p.stat().st_ino) for sid, p in self.paths().items()
        }

    def paths(self):
        if self.src.log_paths:
            return self.src.log_paths()
        return self.src.scan([], self.hub.root)[1]

    def bind(self, job):
        matches = []
        for sid, path in self.paths().items():
            stat = path.stat()
            size, inode = self.start.get(sid, (0, stat.st_ino))
            if stat.st_ino != inode or stat.st_size < size:
                # 日志重建后不向前回扫，避免误采旧聊天。
                self.start[sid] = (stat.st_size, stat.st_ino)
                self.tails.pop(sid, None)
                continue
            if stat.st_size == size:
                continue
            if sid not in self.tails:
                self.tails[sid] = Round(self.src, path, self.prompt, size)
            tail = self.tails[sid]
            if tail.stream.offset == stat.st_size:
                continue
            try:
                tail.buffer = tail.read()
            except InterruptedError:
                # 尚未匹配时只重设当前文件的起点，不影响其他候选会话。
                self.start[sid] = (stat.st_size, stat.st_ino)
                self.tails.pop(sid, None)
                continue
            if tail.found:
                matches.append((sid, tail))
        if len(matches) > 1:
            job.update(status="中断", error="多个会话同时匹配，请重新创建对比")
        elif matches:
            sid, tail = matches[0]
            peer = Hub(
                self.hub.store, self.hub.root, self.hub.discover, self.hub.registry
            )
            with self.hub.lock:
                oid = peer.start(
                    sid,
                    label="行为评估 · " + job["name"] + " · " + job["title"],
                    bound=(self.src, tail),
                )
                self.hub.peers[oid] = peer
            self.peer = peer
            job.update(status="执行中", observation=oid)
            self.tails.clear()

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
