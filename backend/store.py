"""业务层只使用 Store 协议，SQL 和连接配置集中在本文件。"""

from typing import Protocol
from .migrations import upgrade
from pathlib import Path
import os
from sqlalchemy import (
    create_engine,
    Table,
    Column,
    String,
    JSON,
    MetaData,
    select,
    insert,
    update,
    delete,
)


class Store(Protocol):
    # 所有读取都返回独立快照，防止修改对象时污染历史版本
    def get(self, kind: str, key: str) -> dict | None: ...
    def put(self, kind: str, item: dict) -> None: ...
    def rows(self, kind: str) -> list[dict]: ...
    def remove(self, kind: str, key: str) -> None: ...
    def remove_suite(self, suite: str, keys: set[str]) -> bool: ...
    def remove_cases(self, groups: dict[str, set[str]], scope: str) -> bool: ...
    def erase_results(self, groups: dict[str, set[str]]) -> None: ...


class SQLStore:
    def __init__(self, url=None):
        folder = Path(__file__).resolve().parents[1] / "data"
        folder.mkdir(exist_ok=True)
        self.engine = create_engine(
            url or os.getenv("AGENTLENS_DB") or f"sqlite:///{folder / 'agentlens.db'}"
        )
        # 复合主键隔离不同类型的记录。事件随单次任务一起提交，避免半条记录
        meta = MetaData()
        self.table = Table(
            "records",
            meta,
            Column("kind", String(40), primary_key=True),
            Column("key", String(80), primary_key=True),
            Column("body", JSON, nullable=False),
        )
        upgrade(self.engine)

    def where(self, kind, key):
        return (self.table.c.kind == kind) & (self.table.c.key == key)

    def get(self, kind, key):
        with self.engine.connect() as db:
            return db.scalar(select(self.table.c.body).where(self.where(kind, key)))

    def rows(self, kind):
        with self.engine.connect() as db:
            return list(
                db.scalars(select(self.table.c.body).where(self.table.c.kind == kind))
            )

    def put(self, kind, item):
        # 单进程调度写入，数据库事务保证整条更新生效
        key = item["id"]
        with self.engine.begin() as db:
            if db.scalar(select(self.table.c.key).where(self.where(kind, key))):
                db.execute(
                    update(self.table).where(self.where(kind, key)).values(body=item)
                )
            else:
                db.execute(insert(self.table).values(kind=kind, key=key, body=item))

    def remove_suite(self, suite: str, keys: set[str]) -> bool:
        return self.remove_cases({suite: keys}, "groups")

    def remove_cases(self, groups, scope):
        # 在同一个事务内核对组名和题目编号，防止另一页面新增的题目被误删
        table = self.table
        with self.engine.begin() as db:
            current = {}
            for key, body in db.execute(
                select(table.c.key, table.c.body).where(table.c.kind == "cases")
            ):
                current.setdefault(body["suite"], set()).add(key)
            if not groups or scope not in ("all", "groups", "questions"):
                return False
            if scope == "all" and current != groups:
                return False
            if scope == "questions" and len(groups) != 1:
                return False
            for name, keys in groups.items():
                actual = current.get(name, set())
                if (
                    not keys
                    or not keys <= actual
                    or (scope != "questions" and actual != keys)
                ):
                    return False
            self._erase(db, "cases", set().union(*groups.values()))
        return True

    def _erase(self, db, kind, keys):
        # 分块避免超过数据库参数上限；任一块出错，外围事务整体回滚
        ids = list(keys)
        for offset in range(0, len(ids), 500):
            db.execute(
                delete(self.table).where(
                    self.table.c.kind == kind,
                    self.table.c.key.in_(ids[offset : offset + 500]),
                )
            )

    def erase_results(self, groups):
        # 三类批次同一事务提交，任意一步失败则整体回滚。保留工作区文件
        tasks = {key[5:] for key in groups if key.startswith("task-")}
        batches = {key for key in groups if not key.startswith("task-")}
        with self.engine.begin() as db:
            self._erase(db, "bench", tasks)
            self._erase(db, "runs", set().union(*(groups[k] for k in batches)))
            self._erase(db, "batch_names", batches)
            self._erase(db, "removed_results", set(groups))

    def remove(self, kind, key):
        with self.engine.begin() as db:
            db.execute(delete(self.table).where(self.where(kind, key)))
