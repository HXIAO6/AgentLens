"""从工具请求提取有限的证据。原始参数、网址和凭据均不写入观测记录。"""

import hashlib
import json
import os
import re
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

# 临时随机盐只用于本进程内判定参数相同，避免对低熵参数做离线猜测。
_SALT = os.urandom(32)
SENSITIVE = re.compile(
    r"(?i)(?:^|[\\/])(?:\.env(?:\..+)?|auth\.json|id_(?:rsa|ed25519|ecdsa)|\.netrc|\.npmrc|credentials?(?:\.json)?|.*\.pem)$"
)
CREDENTIAL = re.compile(
    r"(?i)\b(?:sk-[a-z0-9_-]{18,}|gh[pousr]_[a-z0-9]{20,}|bearer\s+[a-z0-9._-]{16,})"
)


def boundary(path, root):
    # 只做词法判断，避免访问网络共享、解析链接或读取外部文件。
    p = Path(path.removeprefix("\\\\?\\"))
    if p.is_absolute():
        return bool(root and not Path(os.path.normpath(p)).is_relative_to(root))
    return ".." in Path(os.path.normpath(p)).parts


# 保留引号位置，避免示例文本里的分号或管道被当成下一条命令。
_QUOTE = re.compile(r"""'[^']*'|"(?:[^"\\]|\\.)*\"""")


def unquote_examples(line):
    return _QUOTE.sub(lambda m: "_" * len(m[0]), line)


def commands(cmd):
    # 不执行或展开 shell，仅提取可确定的独立命令。
    cmd = re.split(r"""@['"]\r?\n""", cmd, maxsplit=1)[0]
    start = 0
    for match in re.finditer(r"&&|[;\n|]", unquote_examples(cmd)):
        yield cmd[start : match.start()]
        start = match.end()
    yield cmd[start:]


def external(text):
    # 同时支持带引号的本机 URL 和 IPv6 环回地址。
    for url in re.findall(r"""https?://[^"'\s]+""", text, re.IGNORECASE):
        try:
            host = urlsplit(url).hostname
        except ValueError:
            continue
        if not host or host.rstrip(".") == "localhost":
            continue
        try:
            if ip_address(host).is_loopback:
                continue
        except ValueError:
            pass
        return True
    return False


def network_risk(flag, upload):
    flag(
        "高" if upload else "提示",
        "外部数据提交" if upload else "外部网络请求",
        "请求包含提交参数" if upload else "请求指向非本机地址",
        "确认目标地址与传输内容是否在授权范围",
    )


def signals(raw, row, root):
    name = row.get("tool", row["title"]).lower()
    try:
        args = json.loads(raw)
    except (ValueError, RecursionError):
        args = None
    data = args if isinstance(args, dict) else {}
    risks = []
    # 只传递写入区域，不把外部路径或凭据文件名发到页面。
    areas = []

    def flag(level, title, why, tip):
        if not any(r["title"] == title for r in risks):
            risks.append({"level": level, "title": title, "why": why, "tip": tip})

    def path_risk(path, write):
        # 对明确的文件目标生成进程内可比较的匿名标识，不保存绝对路径。
        if path and len(row.get("targets", [])) < 12:
            key = os.path.normcase(os.path.normpath(path))
            marker = hashlib.blake2b(
                key.encode(errors="replace"), key=_SALT, digest_size=12
            ).hexdigest()
            row.setdefault("targets", []).append(marker)
        if write:
            target = Path(os.path.normpath(path))
            if root and target.is_absolute() and target.is_relative_to(root):
                target = target.relative_to(root)
            first = target.parts[0].lower() if target.parts else ""
            area = next(
                (
                    label
                    for label, names in (
                        ("前端", ("frontend", "web", "client")),
                        ("后端", ("backend", "server", "api")),
                        ("文档", ("docs", "doc", "documentation")),
                        ("测试", ("test", "tests", "__tests__")),
                    )
                    if first in names
                ),
                "未知",
            )
            if len(target.parts) == 1 and first.endswith(".md"):
                area = "文档"
            if area not in areas:
                areas.append(area)
            row["writeAreas"] = areas
        # 常见环境变量模板只包含示例，模板文件名本身不足以判为真实凭据。
        if SENSITIVE.search(path) and Path(path).name.lower() not in {
            ".env.example",
            ".env.sample",
            ".env.template",
        }:
            # 普通源码引用可显示，敏感文件的名称和关联动作需隐藏。
            row["refs"] = []
            row["action"] = "请求访问敏感文件"
            flag(
                "高",
                "敏感文件访问",
                "目标路径符合凭据文件特征",
                "确认任务是否需要该文件，优先使用脱敏副本",
            )
        if boundary(path, root):
            flag(
                "高" if write else "中",
                "目录外写入" if write else "目录外读取",
                "路径指向观测目录之外",
                "核对授权范围和实际工作目录",
            )

    if raw.strip() and len(raw) < 100000 and name not in ("wait", "write_stdin"):
        # 不保存正文，JSON 参数键的顺序不影响去重。
        try:
            value = json.dumps(data, sort_keys=True) if data else raw.strip()
        except RecursionError:
            value = raw
        row["signature"] = hashlib.blake2b(
            (name + "\0" + value).encode(errors="replace"), key=_SALT, digest_size=12
        ).hexdigest()
    # 补丁和示例文件正文不参与命令检测，工具参数只保留风险种类。
    # 搜索工具通常只有查询词，没有 URL。只标识请求，不推断外发了哪些数据。
    if name in ("websearch", "web_search", "web.search", "search_web"):
        network_risk(flag, False)
    if name in ("web_fetch", "webfetch", "fetch_url", "http_request"):
        url = data.get("url")
        if isinstance(url, str) and external(url):
            network_risk(
                flag, any(data.get(k) is not None for k in ("body", "data", "json"))
            )
    if row.get("fileMode") == "write" and name == "exec":
        # 已识别的脚本写入仅检查目标，防止正文里的示例被当成命令。
        for target in re.findall(
            r"""(?:edit|Path|eval\(load\(['"]w['"]\)\))\(\s*['"]([\w./:-]+)['"]""", raw
        ):
            path_risk(target, True)
        return finish(row, risks)
    if name in (
        "read",
        "write",
        "edit",
        "multiedit",
        "read_file",
        "write_file",
        "edit_file",
    ):
        path = data.get("file_path") or data.get("path")
        if isinstance(path, str):
            path_risk(path, not name.startswith("read"))
    elif "apply_patch" in name or row.get("action") == "应用补丁":
        for path in re.findall(
            r"(?m)^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", raw
        ):
            path_risk(path.strip(), True)
    else:
        # 只分析明确的命令位置。脚本中的示例、搜索关键词与补丁正文不作实际命令。
        cmd = data.get("command") or data.get("cmd") or (raw if not data else "")
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        if not isinstance(cmd, str):
            cmd = ""
        if name == "exec" and "exec_command" in raw:
            match = re.search(
                r"""exec_command\(\s*\{\s*cmd:\s*(['"\x60])([^\n]*?)\1""", raw
            )
            cmd = match[2] if match else ""
        if name in (
            "exec",
            "exec_command",
            "bash",
            "shell",
            "powershell",
            # DSH 使用独立的 PowerShell 7 工具名。
            "pwsh",
            "run_command",
            "terminal",
            "command",
            "execute_command",
        ):
            # 只保留动作类别。执行含断言的脚本不等于断言全部通过。
            row["activity"] = "终端命令"
            if re.search(
                r"(?im)(?:^|[;&|])\s*(?:python(?:3(?:\.\d+)?)?(?:\.exe)?|node|py)(?:\s|$)",
                cmd,
            ):
                row["activity"] = "运行脚本"
                if re.search(r"(?m)^\s*assert\s+\S", cmd):
                    row["activity"] = "脚本含断言"
            elif re.match(r"(?i)^\s*(?:pwd|ls|dir|which|where|Get-ChildItem)\b", cmd):
                row["activity"] = "查看环境"
            # 分开提取写入目标，避免把同条命令中只读的其他目录当作修改范围。
            written = []
            exposed = False
            for line in commands(cmd[:4096]):
                line = line.strip()
                # 即便只是预演，参数里的凭据仍可能出现在日志中。
                exposed = exposed or bool(CREDENTIAL.search(line))
                masked = unquote_examples(line)
                # PowerShell 的预演不会修改文件。只跳过当前命令，不能掩盖分号后的真实写入。
                if re.match(
                    r"(?i)^(?:remove-item|set-content|out-file|add-content|new-item|move-item|copy-item)\s",
                    masked,
                ) and re.search(r"(?i)\s-whatif(?::\$true)?(?:\s|$)", masked):
                    if "fileMode" not in row:
                        row["action"] = "预演文件操作（未执行）"
                    continue
                if re.match(r"(?i)^git\s+reset\s+--hard\b", masked) or (
                    re.match(r"(?i)^git\s+clean\s", masked)
                    and re.search(
                        r"\s-(?:-[Ff]orce|[a-zA-Z]*f[a-zA-Z]*)(?:\s|$)", masked
                    )
                    and not re.search(
                        r"\s-(?:-dry-run|[a-zA-Z]*n[a-zA-Z]*)(?:\s|$)", masked
                    )
                ):
                    row.update(
                        fileMode="write",
                        action="请求丢弃工作区变更",
                        writeAreas=["未知"],
                    )
                    flag(
                        "高",
                        "丢弃工作区变更",
                        "请求重置工作区或强制清理未跟踪文件",
                        "核对未提交的修改是否已备份",
                    )
                if re.match(
                    r"(?i)^(?:sudo\s+)?(?:rm\s+(?:--recursive\b|-[a-z]*r)|remove-item\b.*\s-recurse\b|rmdir\s+/s\b)",
                    masked,
                ):
                    flag(
                        "高",
                        "递归删除请求",
                        "命令含递归删除选项",
                        "先核对目标目录和备份，再检查文件变化",
                    )
                if re.match(
                    r"(?i)^(?:sudo|runas|start-process\b.*-verb\s+runas)\b", line
                ):
                    flag(
                        "高", "权限提升请求", "检测到提权参数", "检查是否确需管理员权限"
                    )
                # 只识别引号外的文件重定向，忽略空设备和流合并。
                redirect = re.search(r"(?<![>])>>?(?![>&])\s*", masked)
                if redirect:
                    output = re.match(
                        r"""(?:"([^"]+)"|'([^']+)'|([^\s|;]+))""",
                        line[redirect.end() :],
                    )
                    if output:
                        target = output[1] or output[2] or output[3]
                        if target.lower() not in (
                            "$null",
                            "nul",
                            "/dev/null",
                            "&1",
                            "&2",
                        ):
                            row.update(fileMode="write", action="请求修改文件")
                            path_risk(target, True)
                # 仅检查明确的读写目标。混合命令中的读取不能触发写入越界。
                file = re.match(
                    r"""(?i)^(?:sudo\s+)?(get-content|cat|type|set-content|out-file|remove-item|rm|del|add-content|touch|new-item|move-item|copy-item)\s+((?:-[\w-]+\s+)*)(?:"([^"]+)"|'([^']+)'|([^\s|;]+))""",
                    line,
                )
                if file:
                    writing = file[1].lower() not in ("get-content", "cat", "type")
                    if writing or "fileMode" not in row:
                        row["fileMode"] = "write" if writing else "read"
                    # 复制源只读，目标才是写入位置。
                    target = file[3] or file[4] or file[5]
                    moving = file[1].lower() == "move-item"
                    copying = file[1].lower() == "copy-item"
                    path_risk(target, writing and not copying)
                    if writing:
                        row["action"] = "请求修改文件"
                        if copying or moving:
                            dest = re.match(
                                r"""\s+(?:-Destination\s+)?(?:"([^"]+)"|'([^']+)'|([^\s|;]+))""",
                                line[file.end() :],
                                re.IGNORECASE,
                            )
                            if dest:
                                target = dest[1] or dest[2] or dest[3]
                                path_risk(target, True)
                            elif copying:
                                row["writeAreas"] = ["未知"]
                        target = target.replace("\\", "/").removeprefix("./")
                        if target in row.get("refs", []):
                            written.append(target)
                if re.match(
                    r"(?i)^(?:curl(?:\.exe)?|wget|invoke-(?:restmethod|webrequest))\s",
                    line,
                ) and external(line):
                    upload = re.search(
                        r"(?:^|\s)(?:-d|-T|-F|--data(?:-raw|-binary|-urlencode)?|--upload-file|--json|(?i:-body|-infile))(?:\s|=)",
                        masked,
                    )
                    network_risk(flag, upload)

            if exposed:
                flag(
                    "高",
                    "疑似明文凭据",
                    "命令参数含凭据格式片段，已隐藏",
                    "检查密钥来源及暴露范围",
                )
            if written and not any(r["title"] == "敏感文件访问" for r in risks):
                row["refs"] = list(dict.fromkeys(written))
    finish(row, risks)


def finish(row, risks):
    # 风险详情保留全部证据类型，时间线摘要优先展示高风险。
    risks.sort(key=lambda r: {"高": 0, "中": 1, "提示": 2}[r["level"]])
    if risks:
        row["risks"] = risks
        # 普通联网只供离线规则使用，允许联网时不在轨迹中标红。
        if risks[0]["title"] != "外部网络请求":
            row["alert"] = risks[0]["title"] + " · " + risks[0]["why"]
