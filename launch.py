"""本机启动入口，只在服务可用后打开浏览器。"""

import os, time, threading, webbrowser, socket, urllib.request
import uvicorn
from pathlib import Path


def run():
    port = int(os.getenv("AGENTLENS_PORT", "8767"))
    url = f"http://127.0.0.1:{port}"

    def open_page():
        # 等待初始化和数据迁移，避免浏览器过早打开
        for _ in range(60):
            try:
                with urllib.request.urlopen(url + "/api/state", timeout=2) as r:
                    if r.status == 200:
                        webbrowser.open(url)
                        return
            except OSError:
                time.sleep(0.25)

    if not Path("frontend/dist-next/index.html").exists():
        raise SystemExit("缺少前端文件，请先构建")
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            # 重复双击时验证响应，匹配本应用才复用已有窗口
            try:
                import json

                with urllib.request.urlopen(url + "/api/state", timeout=2) as response:
                    info = json.load(response)
                    if all(k in info for k in ("runs", "rules", "agents", "providers")):
                        if not os.getenv("AGENTLENS_NO_BROWSER"):
                            webbrowser.open(url)
                        print("AgentLens 已在运行", url)
                        return
            except (OSError, ValueError):
                pass
            raise SystemExit("端口已占用，请设置 AGENTLENS_PORT。")
            return
    print(f"AgentLens 本机地址 {url}，按 Ctrl+C 停止。")
    if not os.getenv("AGENTLENS_NO_BROWSER"):
        threading.Thread(target=open_page, daemon=True).start()
    uvicorn.run("backend.main:app", host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    run()
