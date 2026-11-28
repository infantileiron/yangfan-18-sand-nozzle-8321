"""初始建表与轻量列迁移，适配已存在的 Compose 数据卷。

``create_all`` 只建新表，不会给旧表补列；这里对新增列做幂等 ALTER，
保证老版本数据卷升级后直接可用，MySQL 8 与本地 SQLite 测试均兼容。
"""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event)

# 表 -> [(列名, MySQL 列类型)]，仅用于旧卷补列。
COLUMN_ADDITIONS = {
    "runs": [("checkpoint", "JSON")],
    "reviews": [("rules_version", "VARCHAR(32)")],
}


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    _ensure_columns(engine)


def _ensure_columns(engine):
    inspector = inspect(engine)
    present = {
        name: {column["name"] for column in inspector.get_columns(name)}
        for name in inspector.get_table_names()
    }
    dialect = engine.dialect.name
    with engine.begin() as connection:
        for table, columns in COLUMN_ADDITIONS.items():
            if table not in present:
                continue
            for column, column_type in columns:
                if column in present[table]:
                    continue
                # SQLite 无原生 JSON 类型，仅本地测试会走到这里。
                sql_type = "TEXT" if dialect == "sqlite" and column_type == "JSON" else column_type
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
