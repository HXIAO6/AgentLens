"""用户任务入口。解析器只提取明确的用户事件，不在工具输出或助手回答中搜索。"""

import re

BUILTINS = {"codex", "workbuddy", "dsh"}


def normalized(value):
    # 只容忍排版差异，保留数字、大小写和标点的原意。
    return " ".join(value.replace("\ufeff", "").replace("\u200b", "").split())


def configured_reader(spec):
    # 扩展来源声明事件类型、角色和正文路径，无需执行外部代码。
    rule = spec.get("userMessage")
    if (
        not isinstance(rule, dict)
        or not isinstance(rule.get("type"), str)
        or not rule["type"]
    ):
        return None
    fields = spec.get("fields", {})
    if not isinstance(fields, dict):
        return None
    paths = [
        fields.get("type", "type"),
        rule.get("roleField", "role"),
        rule.get("content", "content"),
    ]
    if not all(
        isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", v) for v in paths
    ):
        return None

    def field(row, path):
        for part in path.split("."):
            if not isinstance(row, dict):
                return None
            row = row.get(part)
        return row

    def read(row):
        if field(row, paths[0]) != rule["type"] or field(row, paths[1]) != "user":
            return None
        return workbuddy_query(field(row, paths[2]))

    return read


def workbuddy_query(content):
    # 客户端将上下文和用户任务分块记录。只剥离独立的系统块及最外层任务标签，
    # 不在提醒、引用或混合消息中搜索任务编号，避免关联到其他聊天。
    blocks = content if isinstance(content, list) else [content]
    texts = []
    for block in blocks:
        value = block.get("text") if isinstance(block, dict) else block
        if not isinstance(value, str):
            return ""
        text = value.strip()
        if text.startswith(
            ("<system-reminder ", "<system-reminder>")
        ) and text.endswith("</system-reminder>"):
            continue
        if text:
            texts.append(value)
    if len(texts) == 1:
        text = texts[0].strip()
        if text.startswith("<user_query>") and text.endswith("</user_query>"):
            return text[len("<user_query>") : -len("</user_query>")]
    return "".join(texts)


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
        return workbuddy_query(obj.get("content"))
    else:
        return None
    if isinstance(value, list):
        value = "".join(str(v.get("text", "")) for v in value if isinstance(v, dict))
    return value if isinstance(value, str) else ""
