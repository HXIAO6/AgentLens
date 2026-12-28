"""按筛选范围导出，避免把用户内容当作公式或网页标签。"""

import json, io, html, re
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from .store import Store


def router(db: Store):
    api = APIRouter()

    @api.post("/api/export/{fmt}")
    async def export(fmt: str, ids: list[str]):
        runs = [db.get("runs", key) for key in ids]
        if not runs or None in runs:
            raise HTTPException(400, "请选择有效的运行记录")
        # 重新命名的批次在所有导出格式同步展示
        names = {b["id"]: b["name"] for b in db.rows("batch_names")}
        for r in runs:
            if r["batch"] in names:
                r["batch_name"] = names[r["batch"]]
        columns = [
            "编号",
            "批次名称",
            "时间",
            "来源",
            "智能体",
            "版本",
            "模型",
            "任务",
            "执行",
            "验收",
            "耗时 ms",
            "Token",
            "异常",
            "结果",
            # 保留历史列序，旧记录没有快照就留空
            "机器评测",
            "加权分",
            "答案正确性",
            "工具调用",
            "指令遵循",
        ]
        rows = [
            [
                r["id"],
                r.get("batch_name") or r["date"][:19].replace("T", " "),
                r["date"],
                r["source"],
                r["agent"]["name"],
                r["agent"]["version"],
                r["agent"]["model"],
                r["prompt"],
                r["status"],
                {True: "通过", False: "未通过", None: "未判定"}[r["passed"]],
                None if r.get("external") else r["ms"],
                r["tokens"],
                "、".join(a["name"] for a in r["alerts"]),
                r["answer"],
                r.get("evaluation", {}).get("label"),
                r.get("evaluation", {}).get("score"),
                *(
                    r.get("evaluation", {}).get("parts", {}).get(k, {}).get("state")
                    for k in ("answer", "tool", "instruction")
                ),
            ]
            for r in runs
        ]
        if fmt == "json":
            return Response(
                json.dumps(
                    [{**r, "model": r["agent"]["model"]} for r in runs],
                    ensure_ascii=False,
                    indent=2,
                ),
                media_type="application/json",
            )
        if fmt == "xlsx":
            wb = Workbook()
            ws = wb.active
            ws.title = "运行分析"
            for row in [columns, *rows]:
                ws.append(
                    [
                        re.sub(r"[\x00-\x08\x0b-\x1f]", "", v)
                        if isinstance(v, str)
                        else v
                        for v in row
                    ]
                )
                for cell in ws[ws.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            for c in ws[1]:
                c.font = Font(color="FFFFFF", bold=True)
                c.fill = PatternFill("solid", fgColor="25448A")
                ws.column_dimensions[c.column_letter].width = 25
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            output = io.BytesIO()
            wb.save(output)
            return Response(
                output.getvalue(),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        table = "".join(
            "<tr>"
            + "".join(
                "<td>" + html.escape(str(row[i] if row[i] != None else "—")) + "</td>"
                for i in [1, 2, 5, 6, 7, 8, 9, 10, 11, 12]
            )
            + "</tr>"
            for row in [columns, *rows]
        )
        valid = [r for r in runs if r["passed"] is not None]
        return Response(
            f"""<!doctype html><meta charset="utf-8"><title>运行分析报告</title>
        <style>body{{font:14px sans-serif;margin:4%;color:#173154}}table{{border-collapse:collapse;width:100%;table-layout:fixed}}td{{padding:8px;overflow-wrap:anywhere;border:1px solid #ced7e1}}tr:first-child{{background:#edf3ff}}@page{{size:A4 landscape}}</style>
        <h1>AgentLens · 运行分析报告</h1><p>共 {len(runs)} 条记录　已判定 {len(valid)} 条　通过 {sum(r["passed"] for r in valid)} 条　异常任务 {sum(bool(r["alerts"]) for r in runs)} 条</p>
        <p>来源为演示的数据仅供了解功能，不代表模型实测结果。</p><table>{table}</table>""",
            media_type="text/html",
        )

    return api
