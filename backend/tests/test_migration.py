"""旧数据卷补列迁移：新增列幂等补齐，老数据可继续读写。"""
from sqlalchemy import create_engine, inspect, text

from migrations.bootstrap import migrate
from src.models.review import Review
from src.models.run import Run
from sqlalchemy.orm import sessionmaker


def _has(engine, table, column):
    return column in {item["name"] for item in inspect(engine).get_columns(table)}


def test_legacy_schema_gets_new_columns():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        # 旧版本完整表结构，仅缺本次新增的两个列。
        connection.execute(text(
            "CREATE TABLE runs (id VARCHAR(36) PRIMARY KEY, dataset_id VARCHAR(36), label VARCHAR(100), "
            "parameter FLOAT, actor VARCHAR(160), status VARCHAR(20), result JSON, artifact VARCHAR(100), "
            "error TEXT, lease VARCHAR(36), attempts INTEGER, started_at DATETIME, "
            "finished_at DATETIME, created_at DATETIME)"
        ))
        connection.execute(text(
            "CREATE TABLE reviews (id VARCHAR(36) PRIMARY KEY, run_id VARCHAR(36), decision VARCHAR(20), "
            "samples JSON, note TEXT, reviewer VARCHAR(160), created_at DATETIME)"
        ))
    assert not _has(engine, "runs", "checkpoint")
    assert not _has(engine, "reviews", "rules_version")

    migrate(engine)
    assert _has(engine, "runs", "checkpoint")
    assert _has(engine, "reviews", "rules_version")
    # 幂等：再跑一次不报错。
    migrate(engine)

    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO runs (id, label, parameter, actor, status, checkpoint) "
                 "VALUES ('r1','l',0.08,'a','succeeded', :cp)"),
            {"cp": '{"rules_version":"v1"}'},
        )
        connection.execute(
            text("INSERT INTO reviews (id, run_id, decision, samples, note, rules_version, reviewer) "
                 "VALUES ('v1','r1','approve','[]','n','ver','rev')")
        )
    session = sessionmaker(engine)()
    assert session.get(Run, "r1").checkpoint == {"rules_version": "v1"}
    assert session.get(Review, "v1").rules_version == "ver"
    engine.dispose()


def test_fresh_schema_migration_is_complete():
    engine = create_engine("sqlite:///:memory:")
    migrate(engine)
    tables = set(inspect(engine).get_table_names())
    assert {"runs", "reviews", "datasets", "accounts", "events"} <= tables
    assert _has(engine, "runs", "checkpoint")
    assert _has(engine, "reviews", "rules_version")
    engine.dispose()
