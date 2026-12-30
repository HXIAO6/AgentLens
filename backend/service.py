"""编排配置、导入及历史重算；此处不依赖具体数据库。"""

from .models import Agent, Case, fresh, uid, defaults, now
from .analysis import clean, analyze
from .evaluation.engine import apply_evaluation
from .catalog import TOOLS, execute
from .extensions import BUILTIN
from .store import Store
from datetime import datetime, timedelta


class Service:
    def __init__(self, store: Store):
        self.db = store

    def rules(self):
        return self.db.get("settings", "rules")["values"]

    def save_agent(self, a, key=None, before_save=None):
        old = self.db.get("agents", key) if key else None
        record = clean(a.model_dump())
        record.update(id=key or uid(), version=old["version"] + 1 if old else 1)
        record["created"] = old.get("created", "") if old else now()
        record["updated"] = now()
        # 让配置层在取得正式编号后先处理凭据，业务库只保存公开字段。
        if before_save:
            before_save(record)
        self.db.put("agents", record)
        self.db.put(
            "history", {**record, "agentId": record["id"], "id": uid(), "date": now()}
        )
        return record

    def ingest(self, t):
        d = clean(t.model_dump())
        case = d.pop("case") or Case(prompt=d["prompt"]).model_dump()
        agent = Agent(name="导入轨迹").model_dump()
        agent.update(model=d.pop("model")[:100], version=1, id="external")
        r = fresh(agent, case, uid(), self.rules())
        r.update(d, source="外部")
        # 与本地任务使用同一评分入口，外部缺失的证据由评测层标记
        self.db.put("runs", apply_evaluation(analyze(r, self.rules())))

    def init(self):
        # 意外关机后的任务不能自动重发，避免重复扣费
        # 并存的旧版可能仍在工作，不将另一服务的运行记录判为中断
        import os

        for r in [] if os.getenv("AGENTLENS_SIDECAR") else self.db.rows("runs"):
            if r["status"] in ("排队中", "执行中"):
                r["status"] = "中断"
                self.db.put("runs", r)
        if self.db.get("settings", "initialized"):
            return
        self.db.put("settings", {"id": "rules", "values": defaults()})
        a = self.save_agent(Agent(name="通用工具助手"))
        cases = []
        for k, t in TOOLS.items():
            # 只有内置工具的样例具备人工标注的预期答案
            if k not in BUILTIN:
                continue
            for arg, out in t.samples:
                case = Case(
                    prompt=k + " " + arg, expected=out, tool=k, suite=t.title
                ).model_dump()
                case["id"] = uid()
                self.db.put("cases", case)
                cases.append(case)
        # 演示时间和故障为合成数据，独立标记，方便用户一键过滤
        for day, count in enumerate([14, 23, 16, 29, 20, 18, 10]):
            for i in range(count):
                c = cases[(i * 7 + day * 3) % 36]
                k, v = c["prompt"].split(" ", 1)
                result, _ = execute(k, v, list(TOOLS))
                bad = (i + day * 2) % 11 == 4
                r = fresh(a, c, "sample", defaults())
                ms = 120 + ((i * 53 + day * 37) % 800)
                r.update(
                    date=(
                        datetime.now() - timedelta(days=day, minutes=i * 2)
                    ).isoformat(),
                    source="演示",
                    status="失败" if bad else "完成",
                    passed=not bad,
                    answer="" if bad else result,
                    ms=ms,
                    events=[
                        dict(
                            type="任务",
                            name="接收任务",
                            input=c["prompt"],
                            output=a["name"],
                            status="ok",
                            ms=1,
                        ),
                        dict(
                            type="工具",
                            name=k,
                            input="?" if bad else v,
                            output="参数无效" if bad else result,
                            status="invalid" if bad else "ok",
                            ms=ms - 1,
                        ),
                    ],
                )
                self.db.put("runs", analyze(r, defaults()))
        self.db.put("settings", {"id": "initialized"})
