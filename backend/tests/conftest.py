import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 必须在导入任何 src.* 之前就位：services 在模块加载时绑定 Session/engine。
ARTIFACTS = Path(__file__).parent / ".artifacts"
ARTIFACTS.mkdir(exist_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters-long")
os.environ.setdefault("JWT_ISSUER", "yangfan-18-test")
os.environ.setdefault("ARTIFACTS_DIR", str(ARTIFACTS))
os.environ.setdefault("SEED_DEMO", "false")

import pytest


class _DummyRedis:
    def ping(self):
        return True

    def brpop(self, *args, **kwargs):
        return None

    def pipeline(self):
        class _Pipe:
            def lpush(self, *a):
                return self

            def ltrim(self, *a):
                return self

            def execute(self):
                return []

        return _Pipe()


# 所有以 ``from ... import Session`` 形式绑定会话工厂的模块。
_BOUND_MODULES = [
    "src.services.runs",
    "src.services.reviews",
    "src.services.exports",
    "src.services.datasets",
    "src.services.executor",
    "src.services.auth",
    "src.business.routes",
    "src.main",
    "scripts.seed_demo",
]


@pytest.fixture()
def session(monkeypatch, tmp_path):
    """每个测试一套全新的 SQLite 表结构，并替换各模块已绑定的 Session。

    使用临时文件库并关闭线程检查，使 TestClient 的跨线程请求可访问同一库。
    """
    import importlib
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from migrations.bootstrap import migrate

    db_path = tmp_path / "test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    migrate(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    from src.config import settings
    monkeypatch.setattr(settings, "engine", engine)
    monkeypatch.setattr(settings, "Session", factory)
    monkeypatch.setattr(settings, "redis", _DummyRedis())
    for name in _BOUND_MODULES:
        module = importlib.import_module(name)
        monkeypatch.setattr(module, "Session", factory, raising=False)
    yield factory
    engine.dispose()
