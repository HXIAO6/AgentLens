"""可独立替换的提示规则。匹配到命令文本只表示需要复核。"""

import json
from pathlib import Path
import re

from .files import SECRET

ACTIONS = [
    ("vue-tsc", "检查前端类型"),
    ("testclient", "验证后端接口"),
    ("scripts/python", "运行 Python 脚本"),
    ("get-nettcpconnection", "检查端口"),
    ("invoke-restmethod", "请求本机接口"),
    ("select-string", "搜索代码"),
    ("read_text", "读取文件"),
    ("write_text", "保存修改"),
    ("httpx", "检查接口响应"),
    ("get-location", "检查工作目录"),
    ("ruff check", "检查代码质量"),
    ("start-process", "启动进程"),
    ("stop-process", "停止进程"),
    ("pytest", "运行测试"),
    ("npm.cmd run build", "构建前端"),
    ("prettier", "格式化代码"),
    ("apply_patch", "应用补丁"),
    ("Get-Content", "查看文件"),
    ("Get-ChildItem", "查看目录"),
    ("playwright", "浏览器验证"),
    ("ruff format", "格式化代码"),
    ("view_image", "查看图片"),
]


def file_action(raw, tool, root):
    # 桌面智能体使用 JSON 绝对路径。只保留观测目录内的相对路径，不检查写入正文
    actions = {
        "read": "读取文件",
        "write": "写入文件",
        "edit": "编辑文件",
        "multiedit": "编辑文件",
    }
    name = tool.lower()
    if name not in actions:
        return
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return
    if not isinstance(data, dict):
        return
    value = data.get("file_path") or data.get("path")
    if not isinstance(value, str) or not value:
        return
    path = Path(value.removeprefix("\\\\?\\"))
    result = dict(
        action=actions[name], refs=[], fileMode="read" if name == "read" else "write"
    )
    if path.is_absolute():
        if not root or not path.is_relative_to(root):
            return result
        path = path.relative_to(root)
    if (
        path.anchor
        or ".." in path.parts
        or any(p.startswith(".") for p in path.parts)
        or SECRET.search(path.as_posix())
    ):
        return result
    result["refs"] = [path.as_posix()]
    result["action"] += " · " + path.name
    return result


def inspect_call(raw, history, row, root=None):
    structured = file_action(raw, row.get("tool", ""), root)
    if structured:
        if SECRET.search(raw[:300]) and not structured["refs"]:
            structured["alert"] = "涉及敏感路径，请核对"
        return structured
    # 将包装器中的参数压缩为有限的动作标签，不把脚本、对话或返回正文带到前端
    text = raw.replace("\\\\", "/").replace("\\", "/")
    # 补丁正文往往含有测试用例。只解析补丁头，绝不将示例命令当成真实操作
    if "*** Begin Patch" in raw and (
        "apply_patch" in row["title"] or row.get("tool") == "apply_patch"
    ):
        targets = re.findall(
            r"(?m)^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+?)\s*$", raw
        )
        paths = [t.replace("\\", "/").removeprefix("软著/") for t in targets]
        return {
            "action": "应用补丁",
            "refs": [
                t
                for t in paths
                if not SECRET.search(t)
                and not t.startswith(("/", "."))
                and ":" not in t
            ][:16],
        }
    # 仅识别本项目测试使用的简写调用，无法展开的包装器保留原工具名
    if re.search(r"""eval\(load\(['"]f['"]\)\)""", raw):
        targets = re.findall(r"""['"]([\w/.-]+\.(?:vue|py|css|ts|md))['"]\s*:""", text)
        return {
            "action": "创建源码文件",
            "refs": [p for p in targets if not SECRET.search(p)][:16],
        }
    refs = list(
        dict.fromkeys(
            p
            for p in re.findall(
                r"(?<![\w./-])((?:(?:frontend|backend|scripts|examples|tests|docs)/[\w./-]+|[\w-]+)\.(?:py|ts|vue|js|css|md|html|txt|json|sql|bat))\b",
                text,
            )
            if not SECRET.search(p) and ".." not in p
        )
    )[:16]
    actions = list(dict.fromkeys(v for k, v in ACTIONS if k.lower() in raw.lower()))[:3]
    # 不暴露命令参数、返回正文或凭据。无法确认的步骤只显示公开接口用途
    fallback = {
        "exec": "运行脚本（未识别具体操作）",
        "exec_command": "运行终端命令",
        "wait": "等待后台任务",
        "write_stdin": "读取进程进度",
        "view_image": "查看截图",
    }
    if not actions and refs:
        actions = ["处理项目文件"]
    if not actions and "eval(load(" in raw:
        actions = ["调用脚本辅助函数"]
    action = " · ".join(actions) or fallback.get(row["title"], row["title"])
    if refs:
        action += (
            " · "
            + refs[0].split("/")[-1]
            + (f" 等 {len(refs)} 个路径" if len(refs) > 1 else "")
        )
    info = dict(refs=refs, action=action)
    if re.search(r"(?i)(remove-item|rm)\s+(-recurse|-rf)\b", raw):
        info["alert"] = "出现递归删除指令，需复核目标和执行结果"
    elif re.search(
        r"(?i)(?:get-content|cat|type|read_text|open)\s*[( ]\s*['\" ]*(?:[\w./\\:-]+/)?(?:\.env\b|auth\.json|id_rsa\b)",
        text,
    ):
        info["alert"] = "疑似读取凭据文件，需确认访问目的"
    elif refs and len(history) >= 3:
        prev = [e for e in history if e["kind"] == "tool"][-3:]
        if len(prev) == 3 and all(
            e.get("refs") == refs
            and e.get("action") == info["action"]
            and e["title"] == row["title"]
            for e in prev
        ):
            info["alert"] = "连续四次出现相同动作与路径，请检查是否重复执行"
    return info
