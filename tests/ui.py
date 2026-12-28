"""仅对测试端口运行，采集实际界面并检查完整的本地操作路径。"""

import os
from pathlib import Path
from playwright.sync_api import sync_playwright


# 日常回归截图存入缓存，只有明确准备材料时才指定其他输出目录
root = Path(os.getenv("AGENTLENS_UI_OUTPUT", ".cache/ui-regression"))
root.mkdir(exist_ok=True, parents=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    tab = browser.new_page(viewport={"width": 1440, "height": 960})
    errors = []
    tab.on("pageerror", lambda err: errors.append(str(err)))
    tab.on("dialog", lambda d: d.accept())
    tab.set_default_timeout(6000)
    tab.goto("http://127.0.0.1:18765")

    def btn(name):
        # 工作台的同名入口与侧栏统一，导航测试只点击侧栏
        if name in (
            "工作台",
            "模型能力评测",
            "实时观测",
            "历史会话",
            "自定义数据集评测",
            "智能体任务评测",
            "评测结果",
            "系统设置",
        ):
            return tab.locator("aside").get_by_role("button", name=name, exact=True)
        return tab.get_by_role("button", name=name, exact=True)

    def snap(name):
        tab.wait_for_timeout(600)
        tab.screenshot(path=root / (name + ".png"))

    # 隔离库不启动采集，覆盖配置、单次运行和模型能力评测
    tab.locator(".home").wait_for()
    assert tab.locator("aside button").count() == 8
    tab.locator(".home").get_by_role("button", name="新建模型能力评测").wait_for()
    # 验证评测分组的顺序、页面标题、面包屑和已有书签地址
    entries = [
        ("模型能力评测", "tests"),
        ("自定义数据集评测", "datasets"),
        ("智能体任务评测", "bench"),
        ("评测结果", "compare"),
    ]
    assert tab.locator("aside button").all_inner_texts()[3:7] == [
        name for name, _ in entries
    ]
    snap("home")
    for name, slug in entries:
        btn(name).click()
        tab.get_by_role("heading", name=name, exact=True).first.wait_for()
        assert tab.url.endswith("#" + slug)
        assert tab.title() == name + " · AgentLens"
        assert tab.locator("header b").first.inner_text() == name
    btn("历史会话").click()
    tab.get_by_text("已结束的观测", exact=True).wait_for()
    assert not btn("停止").count()
    btn("系统设置").click()
    btn("工具配置").click()
    btn("试运行").first.click()
    btn("运行工具").click()
    tab.get_by_text("ok · 4680").wait_for()
    btn("关闭").click()
    btn("评测结果").click()
    btn("新建模型能力评测").wait_for()
    btn("运行明细").first.click()
    btn("新建任务").click()
    tab.locator("textarea").fill("calculate 125*36+180")
    tab.get_by_placeholder("可选，留空则待判定").fill("4680")
    btn("提交任务").click()
    tab.locator("tbody tr").first.get_by_text("全部达标", exact=True).wait_for()
    tab.locator("tbody tr").first.click()
    tab.get_by_text("按当前规则重算").wait_for()
    snap("detail")
    btn("按当前规则重算").click()
    btn("关闭").click()
    btn("系统设置").click()
    btn("智能体配置").click()
    btn("创建智能体").click()
    # 避开配置页固定裁判的密钥表单
    tab.locator("form:not(.judge-card form) input").first.fill("离线回归")
    # 拖选名称并在遮罩松开，表单和草稿仍应存在
    field=tab.locator(".shade input").first
    box=field.bounding_box()
    tab.mouse.move(box["x"]+36,box["y"]+12)
    tab.mouse.down()
    tab.mouse.move(10,80,steps=8)
    tab.mouse.up()
    assert field.input_value()=="离线回归"
    btn("保存").click()
    tab.get_by_text("离线回归", exact=True).wait_for()
    # 内置评测是独立入口，暂时离开时仍保留能力选择
    btn("模型能力评测").click()
    tab.locator(".skills input").first.wait_for()
    # 原地址保持可用，侧栏、工作台、面包屑与浏览器标题相互一致
    assert tab.url.endswith("#tests")
    assert tab.title() == "模型能力评测 · AgentLens"
    assert tab.locator("h1").inner_text() == "模型能力评测"
    assert "智能体评测" in tab.locator("header").first.inner_text()
    assert not btn("我的数据集").count()
    # 完整卷与单个细分能力切换时，应始终保留一对 A/B 题
    btn("完整 · 10 题").click()
    tab.get_by_text("预览 50 道题",exact=False).first.wait_for()
    tab.locator("details.topics summary").first.click()
    tab.locator(".group label").filter(has_text="参数错误修复").first.click()
    tab.get_by_text("预览 2 道题",exact=False).first.wait_for()
    btn("清空选择").click()
    tab.locator(".skills input").first.check()
    # 新版每个能力标准抽三组
    btn("标准 · 6 题").click()
    tab.get_by_text("预览 6 道题", exact=False).first.wait_for()
    btn("自定义数据集评测").click()
    btn("智能体出题").click()
    tab.get_by_label("数据集名称", exact=True).wait_for()
    btn("返回").click()
    btn("按能力组卷").click()
    tab.get_by_placeholder("数据集名称（可选）").fill("对照题回归")
    btn("保存 10 题").click()
    tab.get_by_text("已选 10 / 10", exact=True).wait_for()
    btn("模型能力评测").click()
    assert tab.locator(".skills input:checked").count() == 1
    btn("自定义数据集评测").click()
    # 用实际离线工具测试自定义组题、选题和提交，不向外部服务发送数据
    btn("粘贴表格").click()
    tab.get_by_label("数据集名称", exact=True).fill("表格回归")
    tab.get_by_label("粘贴题目和答案").fill("calculate 3+4\t7\ncalculate 8*9\t72")
    btn("预览表格").click()
    btn("保存选中的 2 道题").click()
    tab.get_by_text("已选 2 / 2", exact=True).wait_for()
    # 删除旁边的整组题，确认不切换数据集或清空选题
    btn("删除数据集 对照题回归").click()
    btn("删除数据集 对照题回归").wait_for(state="detached")
    tab.get_by_text("已选 2 / 2", exact=True).wait_for()
    btn("用选中题目评测").click()
    assert "#datasets" in tab.url
    tab.locator(".models input:enabled").first.check()
    assert "× 2 题" in tab.locator(".launch h3").inner_text()
    btn("开始评测").click()
    tab.locator(".compare").wait_for()
    assert "2 道共同题" in tab.locator(".compare").inner_text()
    # 在隔离数据库内验证自动报告、自动判分展示、永久删除与重新进入
    with tab.expect_download() as report:
        # 分项筛选只影响屏幕，下载保留整批统计
        btn("下载整批报告").click()
    assert "全达标率" in report.value.path().read_text(encoding="utf-8-sig")
    tab.locator(".diff>.row button").last.click()
    tab.locator(".diff>details>summary").first.click()
    # 判分入口只展示自动结果与依据
    tab.locator(".answers").first.wait_for()
    assert not tab.locator(".answers textarea").count()
    assert "需人工判分" not in tab.locator(".compare").inner_text()
    tab.locator(".anchor > summary").click()
    assert "需人工判分" not in tab.get_by_label("问题类型").inner_text()
    btn("全部批次").click()
    # 先完成导出检查，再永久删除测试批次
    tab.locator(".result .discard").first.wait_for(state="visible")
    btn("查看分析").first.click()
    tab.locator(".compare").wait_for()
    btn("运行明细").click()
    btn("导入轨迹").click()
    tab.locator("[type=file]").set_input_files("examples/trace.jsonl")
    btn("保存").click()
    tab.get_by_text("已导入轨迹").wait_for()
    btn("导出").click()
    for fmt in ("JSON", "HTML", "XLSX"):
        with tab.expect_download() as download:
            btn(fmt).click()
        assert download.value.path().stat().st_size > 100
    # 刷新后确认批次未进入回收站，原始数据集仍然存在
    btn("评测结果").click()
    if tab.get_by_text("全部批次",exact=True).count():
        btn("全部批次").click()
    # 独立单题任务仍在目录中，只检查刚才创建的双题批次
    target = tab.locator(".result").filter(has_text="2 道共同题")
    # 切换筛选时清除先前的选择，避免把看不见的其他批次带入删除
    tab.get_by_label("全选可删除批次").check()
    tab.get_by_role("button", name="删除选中批次（2）").wait_for()
    tab.get_by_placeholder("搜索批次、模型或智能体").fill("表格回归")
    tab.get_by_role("button", name="删除选中批次（0）").wait_for()
    tab.get_by_role("button", name="删除筛选结果").wait_for()
    tab.get_by_placeholder("搜索批次、模型或智能体").fill("")
    target.locator(".discard").click()
    tab.get_by_text("已永久删除该批次", exact=True).wait_for()
    target.wait_for(state="detached")
    tab.reload()
    tab.locator(".result").first.wait_for()
    assert target.count() == 0
    # 独立回归库验证批量入口实际提交和清空
    tab.get_by_label("全选可删除批次").check()
    tab.get_by_role("button", name="删除选中批次（1）").click()
    tab.get_by_text("暂无匹配的评测批次。").wait_for()
    btn("自定义数据集评测").click()
    tab.get_by_label("选择数据集",exact=True).select_option("表格回归")
    tab.get_by_label("全选题目",exact=True).uncheck()
    tab.get_by_label("calculate 3+4",exact=True).check()
    tab.get_by_role("button",name="删除选中题目（1）").click()
    tab.get_by_text("已选 0 / 1",exact=True).wait_for()
    btn("删除本组全部题目").click()
    tab.get_by_label("勾选数据集 表格回归").wait_for(state="detached")
    tab.locator(".group-check").first.check()
    tab.get_by_role("button",name="删除选中数据集（1）").click()
    tab.get_by_role("button",name="删除选中数据集（0）").wait_for()
    btn("删除全部数据集").click()
    tab.get_by_text("还没有数据集",exact=False).wait_for()
    btn("工作台").click()
    tab.set_viewport_size({"width": 390, "height": 844})
    tab.wait_for_timeout(400)
    assert tab.evaluate("document.documentElement.scrollWidth") <= 390
    assert not errors, errors
    browser.close()
    print("浏览器验证通过")
