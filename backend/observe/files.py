"""受限源码快照。按文件元数据增量比较，不依赖 Git 或平台文件通知。"""

import difflib
import os
import re
import stat
import time
from pathlib import Path

from ..analysis import clean

SKIP = {
    "data",
    "node_modules",
    "target",
    "coverage",
    "__pycache__",
    "build",
    "out",
    "dist",
    "dist-next",
    "env",
    "logs",
    "vendor",
    "site-packages",
    "__snapshots__",
    "venv",
    "cache",
    "appdata",
    "windows",
    "program files",
    "programdata",
}
SUFFIX = {
    ".ts",
    ".tsx",
    ".vue",
    ".py",
    ".js",
    ".css",
    ".html",
    ".md",
    ".txt",
    # 表格任务也需要观测文件，但仍排除 data 等敏感目录。
    ".csv",
    ".toml",
    ".json",
    ".bat",
    ".ps1",
    ".sql",
    ".yaml",
    ".yml",
}
SECRET = re.compile(
    r"(?i)(?:\.env|password|credential|secret|token|auth\.json|private.key|密钥|api.?key|id_rsa)"
)


def allowed(p):
    return not (
        p.name.startswith((".", "~"))
        or p.name.lower() in SKIP
        or SECRET.search(p.name)
        or p.is_symlink()
        or getattr(p.lstat(), "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def scrub(line):
    # 对疑似密钥所在行整体遮盖；源文件原文只在内存比较
    if SECRET.search(line) or re.search(
        r"(?i)\b(?:sk-|gh[pousr]_)[a-zA-Z0-9_-]{16,}|bearer |authorization|-----BEGIN |[a-zA-Z0-9_/-]{48,}",
        line,
    ):
        return "[敏感行已隐藏]"
    return clean(line[:300])


def fail_scan(error):
    # 目录暂时不可读时放弃本次扫描，避免把整个子目录记录为删除
    raise error


def snapshot(root, previous):
    files = {}
    count = 0
    for path, dirs, names in os.walk(root, onerror=fail_scan):
        count += 1
        if count > 1500 or len(files) > 3000:
            raise ValueError("目录过大，请选择更具体的源码目录")
        folder = Path(path)
        dirs[:] = sorted(d for d in dirs if allowed(folder / d))
        for name in sorted(names):
            p = folder / name
            if p.suffix.lower() not in SUFFIX or not allowed(p):
                continue
            key = p.relative_to(root).as_posix()
            st = p.stat()
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
            old = previous.get(key)
            if old and old[0] == stamp:
                files[key] = old
                continue
            content = None
            # 表格可能包含用户数据，只记文件元数据，不读取单元格或保存差异。
            if (
                p.suffix.lower() != ".csv"
                and st.st_size <= 128000
                and p.resolve().is_relative_to(root)
            ):
                try:
                    content = p.read_text("utf-8-sig").splitlines()
                except UnicodeError:
                    pass
            files[key] = (stamp, content)
            if len(files) > 3000:
                raise ValueError("源码文件过多")
    return files


def changes(old, new):
    # 同一文件标识且老路径消失时才识别为移动
    gone = {old[k][0][2]: k for k in old.keys() - new.keys() if old[k][0][2]}
    moved = set()
    for key in sorted(new):
        if key in old and old[key][0] == new[key][0]:
            continue
        src = key if key in old else gone.get(new[key][0][2])
        if src and src != key:
            moved.add(src)
        yield difference(key, src, old[src][1] if src else [], new[key][1])
    for key in sorted(old.keys() - new.keys() - moved):
        yield difference(key, key, old[key][1], [], True)


def difference(key, src, a, b, deleted=False):
    action = (
        "删除" if deleted else "新增" if not src else "重命名" if src != key else "修改"
    )
    e = dict(
        kind="file",
        ts=time.time(),
        title=action,
        path=key,
        origin=src if src != key else None,
    )
    if key.lower().endswith(".csv"):
        return dict(e, note="表格只记录元数据，不采集单元格内容")
    if a is None or b is None or len(a) + len(b) > 6000:
        return dict(e, note="文件较大或非 UTF-8，仅记录元数据")
    lines = list(difflib.unified_diff(a, b, n=2, lineterm=""))[2:]
    e.update(
        plus=sum(x.startswith("+") for x in lines),
        minus=sum(x.startswith("-") for x in lines),
        diff=[x[:1] + scrub(x[1:]) for x in lines[:100]],
        truncated=len(lines) > 100,
    )
    return e
