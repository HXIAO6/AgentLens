"""只读验证本机正在运行的观测台，不切换真实采集状态。"""

from pathlib import Path

from playwright.sync_api import sync_playwright


def check():
    # 运行前先由使用者授权会话。本测试不读取桌面日志，也不会启动新任务
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(8000)
        page.goto("http://127.0.0.1:8767/#observe")
        page.locator(".ob-event").first.wait_for()
        tabs = page.locator(".ob-tools")
        tabs.get_by_text("工具", exact=True).click()
        page.locator(".ob-groups button").first.wait_for()
        tabs.get_by_text("文件", exact=True).click()
        # 点击文件锁定详情，以免新到达的事件抢走用户焦点
        page.locator(".ob-event").first.click()
        page.locator(".ob-body").wait_for()
        page.get_by_text("逐步回放", exact=True).click()
        page.locator(".ob-slider").wait_for()
        page.get_by_text("退出回放", exact=True).click()
        with page.expect_download() as download:
            page.get_by_label("导出观测摘要").click()
        assert "观测摘要" in Path(download.value.path()).read_text("utf8")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    check()
    print("桌面观测界面回归通过")
