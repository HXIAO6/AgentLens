"""只索引本次监听开始后的用户轮次，记录临时标识，不保留消息正文。"""

import hashlib
import os
from dataclasses import dataclass
from difflib import SequenceMatcher

from ..models import uid
from ..observe.events import timestamp
from ..observe.messages import normalized, user_text
from ..observe.streams import JsonStream

_SALT = os.urandom(32)
EXACT = "完整匹配"
OTHER = "内容未匹配"


def message(src, obj):
    return src.message_reader(obj) if src.message_reader else user_text(src.key, obj)


def fingerprint(obj, text):
    # 选择时重新确认是同一条消息，防止轮转或原地重写导致误关联。
    stamp = obj.get("timestamp") or obj.get("time")
    return hashlib.blake2b(
        (str(stamp) + "\0" + text).encode(errors="replace"), key=_SALT, digest_size=16
    ).digest()


class Matcher:
    def __init__(self, prompt, goal):
        marker, _, body = prompt.partition("\n")
        self.prompt = normalized(prompt)
        self.marker = normalized(marker)
        self.body = normalized(body)
        self.goal = normalized(goal or body)

    def classify(self, text):
        value = normalized(text)
        if value == self.prompt:
            return EXACT
        marked = value.startswith(self.marker)
        body = value[len(self.marker) :].strip() if marked else value
        if body == self.body:
            return "缺少编号"
        if body == self.goal:
            return "未带任务限制"
        if marked:
            return "任务内容有差异"
        # 相似度只用于推荐。限制输入规模，防止大型上下文拖慢监听。
        if (
            not value.startswith("【任务对比")
            and len(self.goal) >= 6
            and 0.7 * len(self.goal) <= len(body) <= 1.4 * len(self.goal)
        ):
            if SequenceMatcher(None, self.goal[:480], body[:480]).ratio() >= 0.78:
                return "内容相似"
        return OTHER


@dataclass(frozen=True)
class Choice:
    token: str
    number: int
    reason: str
    when: float
    proof: bytes


class Inbox:
    def __init__(self, src, path, offset, matcher):
        self.src, self.offset, self.matcher = src, offset, matcher
        self.stream = JsonStream(
            path, self.inspect, src.compressed, full=True, stop_on_rotation=True
        )
        self.stream.offset = offset
        self.stream.align = bool(src.compressed and offset)
        self.number = 0
        self.items = []

    def inspect(self, obj):
        text = message(self.src, obj)
        if text is None:
            return
        self.number += 1
        if not text.strip():
            return
        try:
            when = timestamp(obj.get("timestamp") or obj.get("time"))
        except (TypeError, ValueError, OverflowError):
            when = 0
        self.items.append(
            Choice(
                uid(),
                self.number,
                self.matcher.classify(text),
                when,
                fingerprint(obj, text),
            )
        )
        # 每个会话优先保留强匹配，普通请求只保留最近一批。
        if len(self.items) > 100:
            self.items.pop(
                next((i for i, v in enumerate(self.items) if v.reason == OTHER), 0)
            )


class CandidateIndex:
    def __init__(self, src, paths, prompt, goal):
        self.src, self.paths = src, paths
        self.matcher = Matcher(prompt, goal)
        self.start = {}
        self.boxes = {}
        self.ambiguous = False
        for sid, p in paths().items():
            stat = p.stat()
            self.start[sid] = (stat.st_size, stat.st_ino)

    def scan(self):
        paths = self.paths()
        for sid in self.boxes.keys() - paths.keys():
            self.boxes.pop(sid)
        for sid, path in paths.items():
            try:
                stat = path.stat()
                offset, inode = self.start.get(sid, (0, stat.st_ino))
                box = self.boxes.get(sid)
                if (
                    stat.st_ino != inode
                    or stat.st_size < offset
                    or (
                        box
                        and (
                            box.stream.path != path
                            or box.stream.identity != stat.st_ino
                            or stat.st_size < box.stream.offset
                        )
                    )
                ):
                    raise InterruptedError
                if stat.st_size == offset:
                    continue
                if not box:
                    box = self.boxes[sid] = Inbox(self.src, path, offset, self.matcher)
                # 即便长度没变，也核对末尾签名，剔除被原地替换的日志。
                box.stream.read()
            except InterruptedError:
                self.start[sid] = (stat.st_size, stat.st_ino)
                self.boxes.pop(sid, None)
            except FileNotFoundError:
                self.boxes.pop(sid, None)
        exact = [entry for entry in self.entries() if entry[2].reason == EXACT]
        # 多处命中后始终等待人工选择，即使其中一份日志随后消失。
        self.ambiguous |= len(exact) > 1
        if len(exact) == 1 and not self.ambiguous:
            return exact[0]

    def entries(self):
        return (
            (sid, box, item) for sid, box in self.boxes.items() for item in box.items
        )

    def options(self, root, manual=False):
        items = [
            (sid, c) for sid, _, c in self.entries() if manual or c.reason != OTHER
        ]
        if not items:
            return []
        rows, _ = self.src.scan([], root)
        labels = {r["id"]: r for r in rows}
        items.sort(
            key=lambda pair: (
                pair[1].reason != EXACT,
                pair[1].reason == OTHER,
                -pair[1].when,
            )
        )
        result = []
        for sid, c in items:
            row = labels.get(sid, {})
            result.append(
                dict(
                    id=c.token,
                    title=row.get("name") or self.src.name,
                    project=row.get("projectName", ""),
                    turn=c.number,
                    reason=c.reason,
                    when=c.when,
                )
            )
        return result
