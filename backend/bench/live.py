"""把只读 Codex CLI 的公开工具事件传给同一个观测台，不读取桌面聊天。"""

import time
from contextlib import contextmanager

from ..observe.events import event
from ..observe.hub import Hub
from . import TASK_TITLE


class CliStream:
    key = "codex"
    name = "Codex CLI"
    path = None

    def __init__(self):
        self.rows = []

    def open(self, path, recent):
        # 恢复时跳过暂停期间的内容
        self.rows.clear()
        return self

    def read(self):
        rows, self.rows = self.rows, []
        return rows


class CliRegistry:
    def open(self, sid, root, recent):
        source = CliStream()
        return source, source


@contextmanager
def observe_cli(hub, folder, job):
    peer = Hub(hub.store, folder, registry=CliRegistry())
    with hub.lock:
        oid = peer.start(
            "cli:" + job["id"], False, TASK_TITLE + " · Codex · " + job["title"]
        )
        peer.run()
        hub.peers[oid] = peer
        job["observation"] = oid

    def push(kind, key, name="", status=None):
        with peer.lock:
            if peer.state == "采集中":
                peer.tail.rows.append(
                    event(kind, time.time(), key, name, status=status)
                )
                peer.tick()

    try:
        push("start", "")
        yield push
    finally:
        with hub.lock:
            hub.peers.pop(oid, None)
            if peer.active:
                try:
                    push("end", "")
                finally:
                    peer.close()
