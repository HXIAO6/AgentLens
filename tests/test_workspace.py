"""本地文件、外部事件和检索接口的离线回归。"""

import json, base64, asyncio
from pathlib import Path
import httpx, pytest
from backend.bridge import adapt
from backend.research import read_pages, Research, search


@pytest.mark.parametrize(
    "kind,name", [("codex", "command_execution"), ("dsh", "read_file")]
)
def test_adapter(kind, name):
    records = [
        json.loads(line)
        for line in Path("examples/" + kind + "-demo.jsonl").read_text().splitlines()
    ]
    r = {"source": "Codex" if kind == "codex" else "dsh", "events": []}
    adapt(r, records[: len(records) - 2])
    assert r["active"] == name
    adapt(r, records[-2:])
    assert r["ended"] == "完成" and not r["pending"]
    assert [e["name"] for e in r["events"] if e["type"] == "工具"] == [name]


def test_no_command():
    r = {"source": "Codex", "events": []}
    adapt(
        r,
        [
            {
                "type": "item.completed",
                "item": {
                    "type": "command_execution",
                    "command": "private",
                    "aggregated_output": "private",
                    "exit_code": 1,
                },
            }
        ],
    )
    assert "private" not in str(r) and r["events"][0]["status"] == "error"


def test_input_not_path():
    # 仅解析传来的字节，文件名不作为路径使用
    job = Research(
        model="test",
        prompt="提取",
        filename="../secret.txt",
        content=base64.b64encode(b"example").decode(),
    )
    assert read_pages(job)[0][1] == "example"


def test_search(monkeypatch):
    old = httpx.AsyncClient

    def handle(req):
        assert req.url.host == "api.search.brave.com" and req.url.params["q"] == "demo"
        assert req.headers["X-Subscription-Token"] == "test"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {
                            "title": "A",
                            "description": "<b>B</b>",
                            "url": "https://example.org",
                        }
                    ]
                }
            },
        )

    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: old(**kw, transport=httpx.MockTransport(handle)),
    )
    assert asyncio.run(search("demo", "Brave")) == ["A · B https://example.org"]


def test_pdf():
    # 在内存中生成两页中文样例，独立验证中文提取和选页，无需本地手册
    import pymupdf

    with pymupdf.open() as doc:
        for title in ("智能体观测", "任务评测"):
            page = doc.new_page()
            # 嵌入字体映射，确保不同 PDF 阅读器都能还原中文
            page.insert_font(fontname="sample", fontbuffer=pymupdf.Font("china-s").buffer)
            page.insert_text((72, 72), title, fontname="sample")
        data = doc.tobytes()
    job = Research(
        model="test",
        prompt="提取",
        filename="手册.pdf",
        content=base64.b64encode(data).decode(),
        pages="1,2",
    )
    pages = read_pages(job)
    assert [text.strip() for _, text in pages] == ["智能体观测", "任务评测"]


def test_reference():
    # 章节编号不能充当页码
    from backend.research import check_pages

    text = check_pages("第1页，第 4 页", "[第 1 页] 04 创建任务")
    assert text.startswith("第1页") and text.count("页码未核实") == 1
