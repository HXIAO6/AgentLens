"""轻量迁移入口。版本号与结构一并存储，已有表只做兼容性检查。"""

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, Column, String, JSON, Table, MetaData, select


def upgrade(engine):
    with engine.begin() as conn:
        # 每次只应用尚未执行的迁移，识别到更新的数据库时拒绝降级
        versions = Table(
            "schema_versions",
            MetaData(),
            Column("revision", String(10), primary_key=True),
        )
        versions.create(conn, checkfirst=True)
        done = set(conn.scalars(select(versions.c.revision)))
        if done - {"0001"}:
            raise RuntimeError("数据库版本过新，请升级应用")
        if "0001" not in done:
            if not inspect(conn).has_table("records"):
                op = Operations(MigrationContext.configure(conn))
                op.create_table(
                    "records",
                    Column("kind", String(40), primary_key=True),
                    Column("key", String(80), primary_key=True),
                    Column("body", JSON, nullable=False),
                )
            elif {c["name"] for c in inspect(conn).get_columns("records")} != {
                "kind",
                "key",
                "body",
            }:
                raise RuntimeError("已有表结构不兼容，请指定单独的数据库")
            conn.execute(versions.insert().values(revision="0001"))
