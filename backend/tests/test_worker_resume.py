"""worker 级中断续跑：断点落库后重新 claim，只补未完成喷嘴且结果一致。"""
import src.business.pipeline as pipeline
from src.business.pipeline import resume_analyze
from src.business.profile import PROFILE
from src.models.run import Run
from src.services.datasets import save_in
from src.services.executor import claim, execute
from src.utils.csv_data import parse_csv, render_csv
from tests.factories import clean_conditions


def _dataset(session):
    columns = PROFILE["columns"]
    parsed = parse_csv(render_csv(clean_conditions(), [c["key"] for c in columns]), columns)
    with session.begin() as db:
        dataset, _ = save_in(db, "resume", parsed, "analyst@demo.local")
        return dataset.id


def test_executor_resumes_from_persisted_checkpoint(session, monkeypatch):
    dataset_id = _dataset(session)

    # 先用前 4 支喷嘴的部分断点造一个“中断现场”。
    rows = clean_conditions()
    snapshots = []

    class _Boom(Exception):
        pass

    def crash_after_four(snapshot):
        snapshots.append(snapshot)
        if len(snapshot["nozzles"]) == 4:
            raise _Boom()

    try:
        resume_analyze(rows, 0.08, persist=crash_after_four)
    except _Boom:
        pass
    partial = snapshots[-1]
    assert len(partial["nozzles"]) == 4

    with session.begin() as db:
        run = Run(dataset_id=dataset_id, label="resume", parameter=0.08,
                  actor="analyst@demo.local", checkpoint=partial)
        db.add(run)
        db.flush()
        run_id = run.id

    # 续跑时记录真正新算的喷嘴。
    computed = []
    original = pipeline.run_blind

    def tracking(runs, xi, median, iqr, active, full_scaled, saved=None, on_nozzle=None):
        def observe(nozzle, evidence):
            computed.append(nozzle)
            if on_nozzle:
                on_nozzle(nozzle, evidence)
        return original(runs, xi, median, iqr, active, full_scaled=full_scaled,
                        saved=saved, on_nozzle=observe)

    monkeypatch.setattr(pipeline, "run_blind", tracking)
    job = claim()
    assert job[0] == run_id
    execute(job)

    with session() as db:
        run = db.get(Run, run_id)
        assert run.status == "succeeded", run.error
        assert len(run.checkpoint["nozzles"]) == 9
        # 仅 5 支未完成喷嘴被新算，前 4 支原样复用。
        assert set(computed).isdisjoint(partial["nozzles"])
        assert len(computed) == 5
        # 复用的喷嘴证据与断点中的完全一致。
        for nozzle, evidence in partial["nozzles"].items():
            assert run.checkpoint["nozzles"][nozzle] == evidence


def test_executor_ignores_checkpoint_when_xi_changes(session, monkeypatch):
    dataset_id = _dataset(session)
    rows = clean_conditions()
    _result, checkpoint = resume_analyze(rows, 0.08)

    with session.begin() as db:
        run = Run(dataset_id=dataset_id, label="new-xi", parameter=0.12,
                  actor="analyst@demo.local", checkpoint=checkpoint)
        db.add(run)
        db.flush()
        run_id = run.id

    computed = []
    original = pipeline.run_blind

    def tracking(runs, xi, median, iqr, active, full_scaled, saved=None, on_nozzle=None):
        def observe(nozzle, evidence):
            computed.append(nozzle)
            if on_nozzle:
                on_nozzle(nozzle, evidence)
        return original(runs, xi, median, iqr, active, full_scaled=full_scaled,
                        saved=saved, on_nozzle=observe)

    monkeypatch.setattr(pipeline, "run_blind", tracking)
    execute(claim())
    with session() as db:
        run = db.get(Run, run_id)
        assert run.status == "succeeded", run.error
        assert len(computed) == 9  # xi 变化，全部重算
        assert run.checkpoint["xi"] == 0.12
