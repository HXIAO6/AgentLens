"""本机接入注册表。发现只读索引，真正开始时按内部会话标识重新定位日志。"""

from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
from typing import Callable
import json
import os
import sqlite3
import re

from ..analysis import clean
from . import events, streams
from .messages import configured_reader
from .catalog import catalog, local_path, usable
from .desktop import sessions, Tail, recent_offset, HOME


def read_json(path):
    try:
        if path.is_symlink() or path.stat().st_size > 8_000_000:
            return {}
        item = json.loads(path.read_bytes())
        return item if isinstance(item, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def valid(path, base):
    # 客户端不接受日志路径，只能选择已发现的普通本地文件
    try:
        return (
            path.is_file()
            and not path.is_symlink()
            and path.resolve().is_relative_to(base.resolve())
        )
    except OSError:
        return False


@dataclass
class Source:
    key: str
    name: str
    scan: Callable
    decoder: Callable
    detected: bool = True
    compressed: bool = False
    # 被动任务匹配只需要日志位置，不必反复读取标题、项目和桌面配置。
    log_paths: Callable | None = None

    # 可选用户事件映射，仅明确声明后才参与自动对比。
    message_reader: Callable | None = None

    def open(self, path, recent):
        if not self.decoder:
            return Tail(path, recent_offset(path) if recent else path.stat().st_size)
        return streams.JsonStream(path, self.decoder, self.compressed, recent)


def codex_source(discover):
    def scan(history, root):
        paths = discover()
        rows = catalog(paths, history, root) if discover is sessions else []
        return rows, {sid: item[0] for sid, item in paths.items()}

    return Source(
        "codex",
        "Codex",
        scan,
        None,
        discover is not sessions or HOME.is_dir(),
        log_paths=lambda: {sid: item[0] for sid, item in discover().items()},
    )


def from_logs(key, name, base, discover, decode, compressed=False):
    def scan(history, root):
        previous = {
            item["session"]: item["directory"]
            for item in sorted(history, key=lambda x: x["started"])
            if item.get("directory")
        }
        rows = []
        paths = {}
        for sid, title, cwd, project, path, modified in discover(base):
            identity = key + ":" + sid
            if path and valid(path, base):
                modified = path.stat().st_mtime
                paths[identity] = path
            folder = local_path(cwd)
            last = Path(previous.get(identity, ""))
            reuse = last.is_absolute() and (not cwd or last.is_relative_to(folder))
            directory = last if reuse else folder
            rows.append(
                dict(
                    id=identity,
                    name=clean(str(title or "未命名会话"))[:60],
                    projectName=clean(str(project or folder.name or "未归入项目"))[
                        :100
                    ],
                    projectRoot=str(folder) if cwd else "",
                    projectId=key + ":" + str(folder).casefold(),
                    mtime=modified,
                    directory=str(directory) if usable(directory, root) else "",
                    reused=reuse,
                    available=identity in paths
                    and (not compressed or bool(streams.zstd)),
                )
            )
        return sorted(rows, key=lambda r: -r["mtime"]), paths

    def log_paths():
        # 复用与会话选择相同的目录校验，不接受页面传入的文件路径。
        return {
            key + ":" + sid: path
            for sid, _, _, _, path, _ in discover(base)
            if path and valid(path, base)
        }

    return Source(key, name, scan, decode, base.is_dir(), compressed, log_paths)


def dsh_logs(base):
    # 工作区索引过滤归档会话与内部任务，优先选择最新日志格式
    state = read_json(base / "storages/workspace.json")
    archived = set(state.get("global", {}).get("archivedSessionIds", []))
    paths = {}
    for version in ("v3", "v4"):
        for p in (base / "sessions").glob(f"*/*/session.{version}.jsonl.zstd"):
            paths[p.parent.name] = p
    seen = set()
    for project in state.get("tables", {}).get("workspaces", {}).values():
        for sid in project.get("sessionIds", []):
            if not re.fullmatch(r"[\w-]{1,100}", sid) or sid in archived or sid in seen:
                continue
            seen.add(sid)
            item = read_json(
                base / "storages/session_projcache/sessions" / (sid + ".json")
            ).get("record", {})
            title = item.get("rows", {}).get("title", {}).get("val")
            yield (
                sid,
                title,
                project.get("path"),
                project.get("title"),
                paths.get(sid),
                0,
            )


def workbuddy_logs(base):
    # 读取公开的会话标题、目录和空间名称，不查询密钥或聊天数据
    paths = {p.stem: p for p in (base / "projects").glob("*/*.jsonl")}
    with closing(
        sqlite3.connect(
            (base / "workbuddy.db").as_uri() + "?mode=ro", uri=True, timeout=0.3
        )
    ) as db:
        try:
            spaces = dict(
                db.execute(
                    "select primary_folder_path,name from spaces where deleted_at is null"
                )
            )
        except sqlite3.Error:
            spaces = {}
        for sid, title, custom, cwd, modified in db.execute(
            "select id,title,custom_title,cwd,updated_at from sessions where deleted_at is null and coalesce(is_background_automation,0)=0"
        ):
            if sid not in paths and not (custom or title):
                continue
            yield (
                sid,
                custom or title,
                cwd,
                spaces.get(cwd),
                paths.get(sid),
                events.timestamp(modified),
            )


def configured(folder):
    # 只允许本机管理员放入声明文件，每个日志文件对应一个会话，不加载第三方脚本
    for file in folder.glob("*.json"):
        spec = read_json(file)
        directory = Path(str(spec.get("logs", "")))
        if (
            not re.fullmatch("[a-z0-9_-]{1,40}", file.stem)
            or not directory.is_absolute()
            or str(directory).startswith("\\\\")
            or directory == Path(directory.anchor)
        ):
            continue

        def discover(base, config=spec):
            for log in base.glob("*.jsonl"):
                yield (
                    log.name,
                    log.stem,
                    config.get("workspace", ""),
                    config.get("project"),
                    log,
                    0,
                )

        decode = {
            "hooks": events.hooks,
            "otlp": events.otlp,
            "jsonl": events.mapped(spec),
        }.get(str(spec.get("format", "jsonl")))
        if decode:
            source = from_logs(
                "custom-" + file.stem,
                clean(str(spec.get("name") or file.stem))[:40],
                directory,
                discover,
                decode,
            )
            source.message_reader = configured_reader(spec)
            yield source


class Registry:
    def __init__(self, sources):
        self.sources = {item.key: item for item in sources}

    def list(self, history, root):
        sessions_out = []
        providers = []
        for src in self.sources.values():
            note = ""
            rows = []
            if src.detected:
                try:
                    rows, _ = src.scan(history, root)
                    if src.compressed and not streams.zstd:
                        note = "需安装 zstandard 才能读取压缩日志"
                except (
                    OSError,
                    sqlite3.Error,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                ):
                    note = "暂时无法读取会话索引，请刷新或检查版本"
            else:
                note = "未发现本机数据目录"
            sessions_out.extend(dict(r, provider=src.key) for r in rows)
            providers.append(
                dict(
                    id=src.key,
                    name=src.name,
                    detected=src.detected,
                    note=note,
                    count=len(rows),
                    available=sum(r["available"] for r in rows),
                )
            )
        return dict(root=str(root), sessions=sessions_out, providers=providers)

    def open(self, sid, root, recent):
        provider = sid.partition(":")[0] if ":" in sid else "codex"
        src = self.sources.get(provider)
        if not src:
            raise ValueError("未知来源，请刷新会话列表")
        try:
            _, paths = src.scan([], root)
        except (OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
            raise ValueError("会话索引暂不可用，请刷新") from exc
        if sid not in paths:
            raise ValueError("找不到所选会话，请刷新")
        return src, src.open(paths[sid], recent)


def default_registry(discover):
    # 测试注入的发现器不接触用户桌面目录
    sources = [codex_source(discover)]
    if discover is sessions:
        sources.extend(
            [
                from_logs(
                    "dsh",
                    "DSH",
                    Path(os.environ.get("DSH_HOME", Path.home() / ".dsh")),
                    dsh_logs,
                    events.dsh,
                    True,
                ),
                from_logs(
                    "workbuddy",
                    "WorkBuddy",
                    Path(os.environ.get("WORKBUDDY_HOME", Path.home() / ".workbuddy")),
                    workbuddy_logs,
                    events.workbuddy,
                ),
            ]
        )
        sources.extend(
            configured(Path(__file__).resolve().parents[2] / "data/observers")
        )
    return Registry(sources)
