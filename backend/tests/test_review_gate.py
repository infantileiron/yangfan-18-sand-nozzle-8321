"""签审门禁与交接单：当前规则盲验证据才可签发，规则漂移即失效。"""
import pytest
from fastapi import HTTPException

from src.business.gate import GateError, gate_review, handoff_is_current
from src.business.profile import PROFILE
from src.business.rules import RERUN, VALIDATED, rules_version
from src.models.review import Review
from src.models.run import Run
from src.schemas.requests import ReviewRequest
from src.services import exports, reviews
from src.services.datasets import save_in
from src.services.executor import claim, execute
from src.utils.csv_data import parse_csv, render_csv
from tests.factories import clean_conditions, two_conditions_with_clogging


def _persist(session, rows, label="run", parameter=0.08):
    columns = PROFILE["columns"]
    parsed = parse_csv(render_csv(rows, [c["key"] for c in columns]), columns)
    with session.begin() as db:
        dataset, _ = save_in(db, label, parsed, "analyst@demo.local")
        run = Run(dataset_id=dataset.id, label=label, parameter=parameter, actor="analyst@demo.local")
        db.add(run)
        db.flush()
        run_id = run.id
    execute(claim())
    with session() as db:
        run = db.get(Run, run_id)
        assert run.status == "succeeded", run.error
        assert run.checkpoint is not None
        return run_id


def test_approve_blocked_without_validated_evidence(session):
    run_id = _persist(session, clean_conditions())
    with session() as db:
        run = db.get(Run, run_id)
        # 篡改盲验结论模拟“未通过”，门禁必须拒绝。
        for item in run.result["handoff"]["blind_verification"]["nozzles"]:
            item["verdict"] = RERUN
            item["reason"] = "held_out_noise"
        sample = run.result["rows"][0]["sample_id"]
        with pytest.raises(GateError):
            gate_review(run.result, "approve", [sample])


def test_approve_allowed_with_current_blind_evidence(session):
    run_id = _persist(session, clean_conditions())
    with session() as db:
        run = db.get(Run, run_id)
        nozzle = run.result["handoff"]["blind_verification"]["nozzles"][0]["nozzle"]
        samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == nozzle]
        version = gate_review(run.result, "approve", samples)
        assert version == rules_version()
        view = reviews.sign(run_id, ReviewRequest(
            decision="approve", samples=samples, note="盲验通过，签入交接单"), "reviewer@demo.local")
        assert view["rules_version"] == rules_version()


def test_hold_is_allowed_even_when_all_nozzles_rerun(session):
    from src.business.demo import demo_rows
    run_id = _persist(session, demo_rows())
    with session() as db:
        run = db.get(Run, run_id)
        assert all(r["verdict"] == RERUN
                   for r in run.result["handoff"]["blind_verification"]["nozzles"])
        view = reviews.sign(run_id, ReviewRequest(
            decision="hold", samples=[], note="全部留待复跑"), "reviewer@demo.local")
        assert view["decision"] == "hold"


def test_signed_handoff_downloads_then_blocks_after_rule_drift(session, monkeypatch):
    run_id = _persist(session, clean_conditions())
    with session() as db:
        run = db.get(Run, run_id)
        nozzle = run.result["handoff"]["blind_verification"]["nozzles"][0]["nozzle"]
        samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == nozzle]
    reviews.sign(run_id, ReviewRequest(
        decision="approve", samples=samples, note="签发"), "reviewer@demo.local")
    assert exports.signed_download(run_id).status_code == 200

    # 规则更新：旧放行失效。
    from src.business import rules as rules_mod
    import src.business.gate as gate_mod
    monkeypatch.setitem(rules_mod.RULES, "ambiguity_margin", 0.20)
    monkeypatch.setattr(gate_mod, "rules_version", rules_mod.rules_version)
    with pytest.raises(HTTPException) as exc:
        exports.signed_download(run_id)
    assert exc.value.status_code == 409
    with session() as db:
        run = db.get(Run, run_id)
        with pytest.raises(GateError):
            gate_review(run.result, "approve", samples)


def test_rerun_nozzle_samples_cannot_be_approved(session):
    rows = two_conditions_with_clogging()
    run_id = _persist(session, rows)
    with session() as db:
        run = db.get(Run, run_id)
        bad_samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == "NZ-07"]
        with pytest.raises(HTTPException) as exc:
            reviews.sign(run_id, ReviewRequest(
                decision="approve", samples=bad_samples, note="试图放行复跑喷嘴"), "reviewer@demo.local")
        assert exc.value.status_code == 422
        # 同批其他通过的喷嘴仍可正常签发。
        good_nozzle = next(
            n["nozzle"] for n in run.result["handoff"]["blind_verification"]["nozzles"]
            if n["verdict"] == VALIDATED
        )
        good_samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == good_nozzle]
        view = reviews.sign(run_id, ReviewRequest(
            decision="approve", samples=good_samples, note="只放行通过喷嘴"), "reviewer@demo.local")
        assert view["rules_version"] == rules_version()


def test_approve_requires_at_least_one_sample(session):
    run_id = _persist(session, clean_conditions())
    with session() as db:
        run = db.get(Run, run_id)
        with pytest.raises(GateError):
            gate_review(run.result, "approve", [])


def test_review_records_rules_version(session):
    run_id = _persist(session, clean_conditions())
    with session.begin() as db:
        review = db.scalar(__import__("sqlalchemy").select(Review).where(Review.run_id == run_id))
        assert review is None
    with session() as db:
        run = db.get(Run, run_id)
        nozzle = run.result["handoff"]["blind_verification"]["nozzles"][0]["nozzle"]
        samples = [row["sample_id"] for row in run.result["rows"] if row["nozzle"] == nozzle]
    reviews.sign(run_id, ReviewRequest(
        decision="approve", samples=samples, note="x" * 2), "reviewer@demo.local")
    with session() as db:
        review = db.scalar(__import__("sqlalchemy").select(Review).where(Review.run_id == run_id))
        assert review.rules_version == rules_version()


def test_handoff_is_current_helper():
    class _Review:
        rules_version = rules_version()

    result = {"rules_version": rules_version(), "handoff": {}}
    assert handoff_is_current(result, _Review())
    assert not handoff_is_current(result, None)
