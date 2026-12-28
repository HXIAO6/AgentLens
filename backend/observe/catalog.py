"""只读 Codex 名称索引和项目路径，不从聊天正文推断会话名。"""

import json
import sqlite3
from pathlib import Path
from contextlib import closing

from ..analysis import clean
from .files import allowed
from .desktop import HOME


def titles(folder):
    # 同一会话改名后会追加一条记录，最后一个名称才是侧栏显示名
    names = {}
    try:
        with (folder / "session_index.jsonl").open(
            encoding="utf-8-sig", errors="replace"
        ) as stream:
            for line in stream:
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(data, dict):
                    continue
                key, title = data.get("id"), data.get("thread_name")
                if isinstance(key, str) and isinstance(title, str):
                    names[key] = clean(" ".join(title.split())[:60])
    except OSError:
        pass
    return names


def local_path(raw):
    # 统一 Windows 的两种本地路径表示，仅做字符串归一化，不访问网络盘
    raw = raw or ""
    if raw.startswith("\\\\?\\") and raw[5:6] == ":":
        raw = raw[4:]
    return Path(raw)


def read_index(folder):
    # 仅选择会话元数据，绝不读取对话内容。兼容没有项目表的旧版 Codex
    files = [p for p in folder.glob("state_*.sqlite") if p.stem[6:].isdigit()]
    for file in sorted(files, key=lambda p: int(p.stem[6:]), reverse=True):
        try:
            with closing(
                sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=0.2)
            ) as db:
                db.row_factory = sqlite3.Row
                available = {r[1] for r in db.execute("pragma table_info(threads)")}
                if not {"id", "cwd"} <= available:
                    continue
                columns = [
                    k
                    for k in (
                        "id",
                        "cwd",
                        "source",
                        "name",
                        "project_id",
                        "archived",
                        "thread_source",
                        "updated_at",
                    )
                    if k in available
                ]
                threads = {
                    r["id"]: dict(r)
                    for r in db.execute("select " + ",".join(columns) + " from threads")
                }
                try:
                    projects = list(
                        db.execute(
                            "select p.id,p.name,r.path from projects p join project_roots r on r.project_id=p.id order by p.position,r.position"
                        )
                    )
                except sqlite3.Error:
                    projects = []
                return threads, projects
        except (sqlite3.Error, OSError):
            continue
    return {}, []


def project_lookup(folder, projects):
    # 老版桌面端把手动分组放在全局设置中，新版以项目表中的名称为准
    try:
        state = json.loads(
            (folder / ".codex-global-state.json").read_text(encoding="utf-8-sig")
        )
        if not isinstance(state, dict):
            state = {}
    except (ValueError, OSError):
        state = {}
    roots = {}
    for pid, name, path in projects:
        if path:
            roots.setdefault(pid, []).append((local_path(path), name))
    aliases = {}
    for mapping in (
        state.get("app-server-project-id-by-legacy-project-id-by-host") or {}
    ).values():
        if isinstance(mapping, dict):
            aliases.update(mapping)
    for key, item in (state.get("local-projects") or {}).items():
        if not isinstance(item, dict):
            continue
        pid = aliases.get(key, key)
        if pid not in roots:
            roots[pid] = [
                (local_path(p), item.get("name"))
                for p in item.get("rootPaths", [])
                if isinstance(p, str)
            ]
    ungrouped = set(state.get("projectless-thread-ids") or [])
    assignments = state.get("thread-project-assignments") or {}

    def match(key, row, cwd):
        assignment = assignments.get(key) or {}
        old = assignment.get("projectId") if isinstance(assignment, dict) else None
        pid = row.get("project_id") or aliases.get(old, old)
        if key in ungrouped and not pid:
            return "unassigned", "未归入项目", ""
        # 先按显式归属，再按最长根目录匹配，避免子项目被上层目录吞并
        options = [
            (id_, path, name)
            for id_, items in roots.items()
            for path, name in items
            if path.is_absolute()
            and (id_ == pid if pid in roots else cwd.is_relative_to(path))
        ]
        if options:
            project, path, name = max(
                options,
                key=lambda item: (
                    len(item[1].parts) if cwd.is_relative_to(item[1]) else -1
                ),
            )
            return "project:" + project, clean(name or path.name), str(path)
        if cwd.is_absolute():
            return "path:" + str(cwd).casefold(), cwd.name or str(cwd), str(cwd)
        return "unknown", "未识别项目", ""

    return match


def usable(path, root):
    # 与实际启动共用校验，不让自动匹配扩大到盘符、隐藏目录或网络路径
    try:
        return (
            path.is_absolute()
            and not str(path).startswith(chr(92) * 2)
            and ".." not in path.parts
            and path not in (Path(path.anchor), Path.home())
            and path.is_dir()
            and (
                path == root
                or all(
                    allowed(d)
                    for d in [path, *path.parents]
                    if d != Path(path.anchor) and not root.is_relative_to(d)
                )
            )
        )
    except (ValueError, OSError):
        return False


def catalog(found, history, root, folder=HOME.parent):
    names = titles(folder)
    threads, projects = read_index(folder)
    match = project_lookup(folder, projects)

    # 会话存在与能否实时采集分开判断；去掉旧版 80 条截断
    def visible(key):
        row = threads.get(key, {})
        return (
            not row.get("archived")
            and row.get("thread_source") in (None, "user")
            and (key in found or row.get("source") in ("vscode", "desktop"))
        )

    def modified(key):
        return max(
            found.get(key, (None, 0))[1], threads.get(key, {}).get("updated_at") or 0
        )

    keys = sorted(
        filter(visible, set(found) | set(threads)), key=lambda k: (-modified(k), k)
    )
    last = {}
    for item in sorted(history, key=lambda r: r["started"]):
        if item.get("directory"):
            last[item["session"]] = item["directory"]
    results = []
    for key in keys:
        row = threads.get(key, {})
        cwd = local_path(row.get("cwd"))
        project_id, project_name, project_root = match(key, row, cwd)
        previous = Path(last.get(key, ""))
        # 上次明确选择的子项目优先；不把失效的子目录自动扩大为父目录
        reuse = previous.is_absolute() and (
            not row.get("cwd") or previous.is_relative_to(cwd)
        )
        path = previous if reuse else cwd
        directory = str(path) if usable(path, root) else ""
        title = (
            clean(row.get("name") or names.get(key) or "")[:60]
            or (path.name if directory else "")
            or "未命名会话"
        )
        results.append(
            dict(
                id=key,
                mtime=modified(key),
                available=key in found,
                projectId=project_id,
                projectName=project_name,
                projectRoot=project_root,
                name=title,
                directory=directory,
                reused=reuse and bool(directory),
            )
        )
    return results
