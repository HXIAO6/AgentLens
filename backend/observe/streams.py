"""统一的增量 JSONL 读取器。每个观测实例拥有独立游标，不修改源文件。"""

import json
from collections import deque

try:
    import zstandard as zstd
except ImportError:
    zstd = None

LIMIT = 4_000_000
MAGIC = b"\x28\xb5\x2f\xfd"


class JsonStream:
    def __init__(
        self,
        path,
        decode,
        compressed=False,
        recent=False,
        *,
        full=False,
        stop_on_rotation=False,
    ):
        self.path, self.decode, self.compressed = path, decode, compressed
        if compressed and not zstd:
            raise ValueError("缺少 zstandard，暂不能读取压缩日志")
        # 单轮任务绑定后，文件被替换时绝不能重头读取其他聊天。
        self.stop_on_rotation = stop_on_rotation
        self.offset = 0
        self.pending = deque()
        self.identity = path.stat().st_ino
        self.signature = b""
        self.align = False
        if full:
            return
        size = path.stat().st_size
        if not recent:
            self.seek_end()
            return
        # 一次最多回读末尾 4 MB，保留最后一轮，不将整个历史灌入观测台
        self.offset = max(0, size - LIMIT)
        if self.offset:
            with path.open("rb") as f:
                f.seek(self.offset)
                tail = f.read(LIMIT)
                boundary = tail.find(MAGIC if compressed else b"\n")
                self.offset = (
                    size
                    if boundary < 0
                    else self.offset + boundary + int(not compressed)
                )
        recent_rows = deque(maxlen=1000)
        while self.offset < size:
            before = self.offset
            try:
                chunk = self._read()
            except Exception as exc:
                if not zstd or not isinstance(exc, zstd.ZstdError):
                    raise
                raise ValueError("压缩日志暂时无法解析，请关闭回填后重试") from exc
            for row in chunk:
                if row["kind"] == "task" and row["title"] == "任务开始":
                    recent_rows.clear()
                recent_rows.append(row)
            if self.offset == before:
                break
        self.pending = recent_rows

    def seek_end(self):
        self.pending.clear()
        with self.path.open("rb") as f:
            self.offset = f.seek(0, 2)
            # 开始或恢复恰好遇到写入中的压缩帧，只从下一个完整帧头接入
            self.align = self.compressed and self.offset > 0
            self._mark(f)

    def _mark(self, f):
        f.seek(max(0, self.offset - 32))
        self.signature = f.read(min(32, self.offset))

    def _lines(self, f):
        if not self.compressed:
            for _ in range(500):
                line = f.readline(LIMIT + 1)
                if not line:
                    return
                if not line.endswith(b"\n"):
                    if len(line) <= LIMIT:
                        return
                    # 跳过超长行，避免在半行处解析
                    while line and not line.endswith(b"\n"):
                        line = f.readline(65536)
                    self.offset = f.tell()
                    continue
                self.offset = f.tell()
                yield line
            return
        # DSH 以多个独立的 Zstd 帧追加。帧写完后才提交游标，部分帧留到下次轮询
        stop = self.offset + LIMIT
        for _ in range(500):
            if self.offset >= stop:
                return
            f.seek(self.offset)
            block = f.read(8192)
            if not block:
                return
            if self.align:
                marker = block.find(MAGIC)
                if marker < 0:
                    self.offset += max(0, len(block) - 3)
                    if len(block) < 8192:
                        return
                    continue
                self.offset += marker
                block = block[marker:]
                self.align = False
            reader = zstd.ZstdDecompressor(
                max_window_size=32 * 1024 * 1024
            ).decompressobj()
            output = bytearray()
            while block:
                output.extend(reader.decompress(block))
                if len(output) > 32_000_000:
                    raise ValueError("单帧过大")
                if reader.eof:
                    break
                block = f.read(8192)
            if not reader.eof:
                return
            self.offset = f.tell() - len(reader.unused_data)
            for line in output.splitlines():
                if len(line) <= LIMIT:
                    yield line

    def _read(self):
        rows = []
        stat = self.path.stat()
        with self.path.open("rb") as f:
            f.seek(max(0, self.offset - 32))
            if (
                stat.st_ino != self.identity
                or stat.st_size < self.offset
                or (self.signature and f.read(len(self.signature)) != self.signature)
            ):
                if self.stop_on_rotation:
                    raise InterruptedError("会话日志已轮转")
                self.offset = 0
                self.identity = stat.st_ino
                self.align = False
            f.seek(self.offset)
            for line in self._lines(f):
                try:
                    row = self.decode(json.loads(line))
                    if row:
                        rows.extend(row if isinstance(row, list) else [row])
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    OverflowError,
                    RecursionError,
                ):
                    continue
            self._mark(f)
        return rows

    def read(self):
        if self.pending:
            result = list(self.pending)
            self.pending.clear()
            return result
        return self._read()
