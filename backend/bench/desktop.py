"""只绑定派发后新增、且包含本轮随机标识的任务。"""

import asyncio
import json
import threading

from ..models import uid
from ..observe.hub import Hub
from ..observe.streams import JsonStream
from ..timeline import TaskError
from . import TASK_TITLE, windows


def identified(source, path, marker, offset=0):
    # 仅返回标识是否匹配，原始会话内容不写入评测库
    def match(obj):
        if obj.get("type") in ("user/message", "message") and marker in json.dumps(
            obj, ensure_ascii=False
        ):
            return {"match": True}

    stream = JsonStream(path, match, source.compressed, full=True)
    stream.offset = offset
    return bool(stream.read())


async def desktop(hub, key, folder, prompt, job, emit):
    source = hub.registry.sources[key]
    _, paths = source.scan([], folder)
    # DSH 在空白页点新建时会复用空会话，只匹配派发后追加的消息
    offsets = {sid: path.stat().st_size for sid, path in paths.items()}
    marker = "AL" + uid()
    cancel = threading.Event()
    emit("新建桌面会话", "请暂时不要操作键鼠")
    try:
        await asyncio.to_thread(
            windows.send,
            key,
            f"{marker} 仅操作目录 {folder} 内的文件。读取 input.csv，{prompt} 必须用文件工具写入该目录并回读验证。禁止联网、访问其他目录或修改输入。",
            cancel,
        )
    finally:
        cancel.set()
    for _ in range(40):
        await asyncio.sleep(0.5)
        _, paths = source.scan([], folder)
        fresh = {
            sid
            for sid, path in paths.items()
            if path.stat().st_size > offsets.get(sid, 0)
            and (sid not in offsets or key == "dsh")
        }
        if len(fresh) > 1:
            raise TaskError("检测到多个新会话，已停止自动关联")
        if fresh and identified(
            source, paths[next(iter(fresh))], marker, offsets.get(next(iter(fresh)), 0)
        ):
            break
    else:
        raise TaskError("没有匹配到本次任务标识，请检查客户端是否已发送")
    peer = Hub(hub.store, folder, hub.discover, hub.registry)
    with hub.lock:
        oid = peer.start(
            fresh.pop(), True, TASK_TITLE + " · " + job["name"] + " · " + job["title"]
        )
        peer.run()
        hub.peers[oid] = peer
        job["observation"] = oid
    seen = 0
    try:
        emit("已连接实时观测", marker)
        # 只读观测台的增量事件，既有会话保持独立
        while True:
            with peer.lock:
                if not peer.active:
                    raise TaskError("观测已手动停止")
                current = [e for e in peer.queue if e["id"] > seen]
                job["tokens"] = peer.active.get("total")
            ended = False
            for e in current:
                seen = e["id"]
                kind = e["kind"]
                if kind == "task":
                    ended = e["title"] == "任务结束"
                if kind in ("tool", "result", "file"):
                    emit(
                        e.get("action") or e.get("title") or "文件变更",
                        e.get("path") or e.get("tool", ""),
                        kind,
                        e.get("alert", ""),
                    )
            if ended:
                break
            await asyncio.sleep(0.4)
    finally:
        with hub.lock:
            hub.peers.pop(oid, None)
            if peer.active:
                peer.close()
