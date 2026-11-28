"""真实 HTTP 链路：登录、提交计算、域接口盲验证据、签审门禁与交接单。"""
import pytest
from fastapi.testclient import TestClient

from src.config import settings
from src.utils.passwords import hash_password
from tests.factories import clean_conditions, two_conditions_with_clogging
from tests.test_http_flows import _run


@pytest.fixture()
def client(session):
    from src.main import app
    from src.models.account import Account
    with session.begin() as db:
        for email, role in (
            ("analyst@demo.local", "analyst"),
            ("reviewer@demo.local", "reviewer"),
            ("viewer@demo.local", "viewer"),
        ):
            db.add(Account(email=email, role=role, password_hash=hash_password("pw-2026-demo")))
    with TestClient(app) as test_client:
        yield test_client


def _token(client, email):
    response = client.post("/api/auth/login", json={"email": email, "password": "pw-2026-demo"})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def test_full_http_flow_approve_and_handoff(client, session):
    analyst = _token(client, "analyst@demo.local")
    reviewer = _token(client, "reviewer@demo.local")
    run_id = _run(session, clean_conditions())

    # 域接口：盲验证据与规则时效。
    response = client.get(
        f"/api/domain/nozzle-consolidation/{run_id}",
        headers={"Authorization": f"Bearer {analyst}"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["rules_current"] is True
    assert payload["holdout"] == "grouped_by_nozzle"
    assert all(n["verdict"] == "validated" for n in payload["blind_verification"]["nozzles"])

    # 未登录被拒。
    assert client.get(f"/api/domain/nozzle-consolidation/{run_id}").status_code == 401

    # 分析员不能签审。
    with session() as db:
        from src.models.run import Run
        run = db.get(Run, run_id)
        samples = [r["sample_id"] for r in run.result["rows"] if r["nozzle"] == "NZ-01"]
    forbidden = client.post(
        f"/api/runs/{run_id}/review",
        headers={"Authorization": f"Bearer {analyst}"},
        json={"decision": "approve", "samples": samples, "note": "越权签发"},
    )
    assert forbidden.status_code == 403

    # 复核员正常签发并下载交接单。
    approved = client.post(
        f"/api/runs/{run_id}/review",
        headers={"Authorization": f"Bearer {reviewer}"},
        json={"decision": "approve", "samples": samples, "note": "盲验通过，签入交接单"},
    )
    assert approved.status_code == 201, approved.text
    assert approved.json()["rules_version"] == payload["rules_version"]

    handoff = client.get(
        f"/api/runs/{run_id}/handoff.csv",
        headers={"Authorization": f"Bearer {reviewer}"},
    )
    assert handoff.status_code == 200
    assert "rules_version" in handoff.text


def test_http_gate_blocks_rerun_nozzle(client, session):
    run_id = _run(session, two_conditions_with_clogging())
    reviewer = _token(client, "reviewer@demo.local")
    with session() as db:
        from src.models.run import Run
        run = db.get(Run, run_id)
        bad = [r["sample_id"] for r in run.result["rows"] if r["nozzle"] == "NZ-07"]
    response = client.post(
        f"/api/runs/{run_id}/review",
        headers={"Authorization": f"Bearer {reviewer}"},
        json={"decision": "approve", "samples": bad, "note": "试图放行复跑喷嘴"},
    )
    assert response.status_code == 422
    assert "NZ-07" in response.json()["detail"]

    # hold 不被门禁拦截。
    hold = client.post(
        f"/api/runs/{run_id}/review",
        headers={"Authorization": f"Bearer {reviewer}"},
        json={"decision": "hold", "samples": [], "note": "堵塞喷嘴留待复跑"},
    )
    assert hold.status_code == 201, hold.text


def test_healthz_reports_ok(client):
    assert client.get("/healthz").json() == {"status": "ok"}
