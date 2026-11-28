"""业务路由与端到端服务流：域接口证据、签审门禁与交接单。"""
import pytest
from fastapi import HTTPException

from src.business.profile import PROFILE
from src.business.rules import RERUN, VALIDATED, rules_version
from src.business.routes import consolidation_plan
from src.models.run import Run
from src.schemas.requests import ReviewRequest
from src.services import exports, reviews
from src.services.datasets import save_in
from src.services.executor import claim, execute
from src.utils.csv_data import parse_csv, render_csv
from tests.factories import clean_conditions


def _run(session, rows, parameter=0.08):
    columns = PROFILE["columns"]
    parsed = parse_csv(render_csv(rows, [c["key"] for c in columns]), columns)
    with session.begin() as db:
        dataset, _ = save_in(db, "integration", parsed, "analyst@demo.local")
        run = Run(dataset_id=dataset.id, label="integration", parameter=parameter, actor="analyst@demo.local")
        db.add(run)
        db.flush()
        run_id = run.id
    execute(claim())
    return run_id


def test_domain_route_exposes_blind_evidence_and_currency(session):
    run_id = _run(session, clean_conditions())
    payload = consolidation_plan(run_id)
    assert payload["run_id"] == run_id
    assert payload["rules_version"] == rules_version()
    assert payload["current_rules_version"] == rules_version()
    assert payload["rules_current"] is True
    assert payload["holdout"] == "grouped_by_nozzle"
    assert len(payload["blind_verification"]["nozzles"]) == 9
    assert all(item["verdict"] == VALIDATED for item in payload["blind_verification"]["nozzles"])
    # 每条建议都带规则版本与中文复跑原因。
    for item in payload["recommendations"]:
        assert item["rules_version"] == rules_version()
        assert item["reason_label"]


def test_domain_route_requires_succeeded(session):
    with session.begin() as db:
        run = Run(dataset_id="x" * 36, label="pending", parameter=0.08, actor="a")
        db.add(run)
        db.flush()
        pending_id = run.id
    with pytest.raises(HTTPException) as exc:
        consolidation_plan(pending_id)
    assert exc.value.status_code == 409


def test_end_to_end_approve_then_handoff_csv(session):
    run_id = _run(session, clean_conditions())
    with session() as db:
        run = db.get(Run, run_id)
        nozzle = run.result["handoff"]["blind_verification"]["nozzles"][0]["nozzle"]
        samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == nozzle]
    reviews.sign(run_id, ReviewRequest(
        decision="approve", samples=samples, note="盲验通过签入"), "reviewer@demo.local")
    response = exports.signed_download(run_id)
    body = response.body.decode("utf-8-sig")
    assert "rules_version" in body
    assert all(sample in body for sample in samples)


def test_demo_dataset_all_rerun_but_hold_works(session):
    from src.business.demo import demo_rows
    run_id = _run(session, demo_rows())
    payload = consolidation_plan(run_id)
    assert all(item["verdict"] == RERUN for item in payload["blind_verification"]["nozzles"])
    assert all(item["action"] == "单独复跑" for item in payload["recommendations"])
    view = reviews.sign(run_id, ReviewRequest(
        decision="hold", samples=[], note="六支全部留待复跑"), "reviewer@demo.local")
    assert view["decision"] == "hold"
