"""可选的 Windows 桌面派发。仅支持本机校准过的窗口，识别不符就停。"""

import ctypes
import json
import time
from pathlib import Path
from threading import Lock

from ..timeline import TaskError

PROFILE = Path(__file__).resolve().parents[2] / "data" / "desktop-profiles"
LOCK = Lock()
APPS = {"dsh": "DeepSeek Harness.exe", "workbuddy": "WorkBuddy-app.exe"}


def locate(key):
    import win32api as api
    import win32gui as gui
    import win32process as proc

    found = []

    def visit(h, _):
        if gui.IsWindowVisible(h) and gui.GetClassName(h) == "Chrome_WidgetWin_1":
            try:
                handle = api.OpenProcess(
                    1040, False, proc.GetWindowThreadProcessId(h)[1]
                )
                exe = Path(proc.GetModuleFileNameEx(handle, 0))
                if exe.name == APPS[key]:
                    found.append((h, str(exe)))
            except api.error:
                return

    gui.EnumWindows(visit, None)
    if len(found) != 1:
        raise TaskError("请只打开一个目标客户端主窗口")
    return found[0]


def profile(key):
    return json.loads((PROFILE / (key + ".json")).read_text(encoding="utf8"))


def ready(key):
    try:
        from PIL import ImageGrab

        return bool(ImageGrab and locate(key)[1] == profile(key)["exe"])
    except (ImportError, OSError, TaskError, ValueError, KeyError):
        return False


def signature(rect, box):
    # 只比对按钮文字及空输入框提示的明暗轮廓，不落盘截图
    from PIL import ImageGrab

    x, y = rect[:2]
    a, b, c, d = box
    pixels = ImageGrab.grab((x + a, y + b, x + c, y + d)).convert("L")
    return "".join("1" if v >= 145 else "0" for v in pixels.tobytes())


def send(key, text, cancel):
    import win32api as api
    import win32gui as gui

    with LOCK:
        p = profile(key)
        h, exe = locate(key)
        error = TaskError(
            "桌面校验失败，请保持已校准的窗口大小、新建入口可见且不要切换焦点"
        )
        if p["exe"] != exe or gui.IsIconic(h):
            raise error
        rect = gui.GetWindowRect(h)
        if [rect[2] - rect[0], rect[3] - rect[1]] != p["size"]:
            raise error
        if gui.GetForegroundWindow() != h:
            api.keybd_event(18, 0, 0, 0)
            api.keybd_event(18, 0, 2, 0)
            gui.SetForegroundWindow(h)

        def guard():
            if (
                cancel.is_set()
                or gui.GetForegroundWindow() != h
                or gui.GetWindowRect(h) != rect
            ):
                raise error

        def matches(name):
            guard()
            bits = signature(rect, p[name])
            # 新建按钮在空白页和会话页的高亮状态不同，分别验证，不放松阈值
            refs = [p[name + "Bits"]]
            if name == "new" and p.get("newIdle"):
                refs.append(p["newIdle"])
            return any(
                len(bits) == len(ref)
                and sum(a != b for a, b in zip(bits, ref)) < len(bits) * 0.025
                for ref in refs
            )

        def click(name):
            if not matches(name):
                raise error
            a, b, c, d = p[name]
            point = (rect[0] + (a + c) // 2, rect[1] + (b + d) // 2)
            if gui.GetAncestor(gui.WindowFromPoint(point), 2) != h:
                raise error
            old = api.GetCursorPos()
            api.SetCursorPos(point)
            try:
                guard()
                api.mouse_event(2, 0, 0)
                api.mouse_event(4, 0, 0)
            finally:
                api.SetCursorPos(old)

        time.sleep(0.8)
        click("new")
        time.sleep(1.3)
        click("blank")
        time.sleep(0.3)
        if not matches("blank"):
            raise error
        # 逐字发送 Unicode，避免改动剪贴板。只允许单行内置任务
        if any(ord(ch) < 32 or ord(ch) > 65535 for ch in text):
            raise error

        class Key(ctypes.Structure):
            _fields_ = [
                ("vk", ctypes.c_ushort),
                ("scan", ctypes.c_ushort),
                ("flags", ctypes.c_uint),
                ("time", ctypes.c_uint),
                ("extra", ctypes.c_size_t),
            ]

        class Input(ctypes.Structure):
            _fields_ = [
                ("kind", ctypes.c_ulong),
                ("key", Key),
                ("pad", ctypes.c_byte * 8),
            ]

        for ch in text:
            guard()
            for flag in [4, 6]:
                event = Input(1, Key(0, ord(ch), flag))
                if (
                    ctypes.windll.user32.SendInput(
                        1, ctypes.byref(event), ctypes.sizeof(event)
                    )
                    != 1
                ):
                    raise error
        time.sleep(0.6)
        if matches("blank") or not matches("new"):
            raise error
        guard()
        api.keybd_event(13, 0, 0, 0)
        api.keybd_event(13, 0, 2, 0)
