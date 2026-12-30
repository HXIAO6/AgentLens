"""密钥只交给当前 Windows 用户的凭据管理器，不进入业务库或项目目录。"""

import hashlib
import os
from pathlib import Path

from fastapi import HTTPException

if os.name == "nt":
    import win32cred
    import pywintypes


def supported():
    return os.name == "nt"


def target(slot):
    # 用项目、数据库和角色区分凭据。目标名不包含接口地址、数据库连接串或密钥。
    scope = (
        str(Path(__file__).resolve().parents[1]) + "|" + os.getenv("AGENTLENS_DB", "")
    )
    return "AgentLens/v1/" + hashlib.sha256((scope + "|" + slot).encode()).hexdigest()


def read(slot, binding):
    # 接口地址也必须一致，防止把之前的密钥发给新地址。
    if os.name != "nt":
        return ""
    try:
        record = win32cred.CredRead(target(slot), win32cred.CRED_TYPE_GENERIC)
        if record["UserName"] == hashlib.sha256(binding.encode()).hexdigest():
            # pywin32 写入 Unicode 字符串，读取时返回小端 UTF-16 字节。
            blob = record["CredentialBlob"]
            return blob if isinstance(blob, str) else blob.decode("utf-16-le")
    except (pywintypes.error, UnicodeError, KeyError):
        # 凭据不存在或无法读取时仍允许用户进入页面重新配置。
        pass
    return ""


def save(slot, binding, key):
    # 非 Windows 保持原来的进程内模式，绝不降级写入明文文件。
    if os.name != "nt":
        return
    try:
        if not key:
            win32cred.CredDelete(target(slot), win32cred.CRED_TYPE_GENERIC)
            return
        win32cred.CredWrite(
            {
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": target(slot),
                "UserName": hashlib.sha256(binding.encode()).hexdigest(),
                "CredentialBlob": key,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            },
            0,
        )
    except (pywintypes.error, ValueError, TypeError, OverflowError) as exc:
        if not key and getattr(exc, "winerror", None) == 1168:
            return
        raise HTTPException(
            503, "无法更新 Windows 凭据，请检查系统权限或密钥长度"
        ) from None
