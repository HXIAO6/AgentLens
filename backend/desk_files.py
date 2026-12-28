"""授权目录只读索引。模型和执行器都只接收用户逐项选中的文本快照。"""

from pathlib import Path
import os, stat, base64, zipfile, io


from .research import read_pages, Research
from .analysis import clean

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "benchmark"
TYPES = {".csv", ".md", ".txt", ".pdf", ".xlsx", ".docx", ".py", ".ts", ".json"}
SKIP = {
    "node_modules",
    "venv",
    "__pycache__",
    "dist",
    "target",
    "windows",
    "appdata",
    "program files",
    "programdata",
}


def eligible(p):
    # 排除指向外部的链接、Windows 联接、隐藏目录、常见凭据与配置
    return not (
        p.name.startswith((".", "~"))
        or p.name.lower() in SKIP
        or any(
            s in p.name.lower()
            for s in (
                "secret",
                "credential",
                "password",
                "token",
                "private_key",
                "auth.json",
                "密钥",
            )
        )
        or p.is_symlink()
        or getattr(p.lstat(), "st_file_attributes", 0)
        & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_HIDDEN)
    )


def index(directory):
    raw = Path(directory)
    if not raw.is_absolute() or str(raw).startswith("\\\\") or ".." in raw.parts:
        raise ValueError("请选择本机具体文件夹")
    if any(not eligible(d) for d in [raw, *raw.parents] if d != Path(d.anchor)):
        raise ValueError("不支持隐藏目录、联接及敏感路径")
    root = raw.resolve(strict=True)
    if root == Path(root.anchor) or not root.is_dir() or root == Path.home():
        raise ValueError("不能授权整个盘符或主目录")
    found = []
    checked = 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        here = Path(folder)
        checked += 1
        if checked > 250:
            break
        dirs[:] = (
            sorted(d for d in dirs if eligible(here / d))[:50]
            if len(here.relative_to(root).parts) < 5
            else []
        )
        for name in sorted(files):
            p = here / name
            if p.suffix.lower() not in TYPES or not eligible(p) or not p.is_file():
                continue
            st = p.stat()
            if st.st_size > 16 * 1024**2:
                continue
            found.append(
                dict(
                    path=p.relative_to(root).as_posix(),
                    size=st.st_size,
                    stamp=str(st.st_mtime_ns),
                )
            )
            if len(found) == 200:
                return found
    return found


def extract(p, raw):
    # 不运行宏或公式。工作簿按首表读取，Word 取段落及表格
    ext = p.suffix.lower()
    if ext in (".xlsx", ".docx"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(v.file_size for v in z.infolist()) > 48 * 1024**2:
                raise ValueError("压缩文档展开过大")
        if ext == ".xlsx":
            from openpyxl import load_workbook

            book = load_workbook(
                io.BytesIO(raw), read_only=True, data_only=True, keep_links=False
            )
            try:
                return "\n".join(
                    "\t".join("" if v is None else str(v)[:200] for v in row)
                    for row in book.worksheets[0].iter_rows(
                        max_row=100, max_col=24, values_only=True
                    )
                    if any(v is not None for v in row)
                )
            finally:
                book.close()
        from docx import Document

        doc = Document(io.BytesIO(raw))
        return "\n".join(
            [a.text for a in doc.paragraphs[:200]]
            + [
                "\t".join(c.text for c in row.cells)
                for t in doc.tables[:4]
                for row in t.rows[:40]
            ]
        )
    if ext == ".pdf":
        return "\n".join(
            k + " " + v
            for k, v in read_pages(
                Research(
                    model="local",
                    prompt="阅读",
                    filename=p.name,
                    content=base64.b64encode(raw).decode(),
                )
            )
        )
    return raw.decode("utf-8-sig")


def snapshots(directory, selection):
    # 提交前再次检查索引，不能传入任意路径或引用已更新文件
    available = {item["path"]: item for item in index(directory)}
    out = {}
    for item in selection:
        name = item.path
        if name not in available or item.stamp != available[name]["stamp"]:
            raise ValueError("文件已变更，请刷新目录")
        root = Path(directory).resolve(strict=True)
        p = root / name
        if not p.resolve(strict=True).is_relative_to(root) or not eligible(p):
            raise ValueError("文件不在工作区内")
        with p.open("rb") as fh:
            raw = fh.read(16 * 1024**2 + 1)
        if len(raw) > 16 * 1024**2:
            raise ValueError("文件超过 16 MB")
        text = extract(p, raw).strip()
        if not text:
            raise ValueError("没有提取到文字，请检查文档")
        out[name] = clean(text[:4000] + ("\n[摘录截断]" if len(text) > 4000 else ""))
    return out
