"""断点续跑：同规则下中断只补未完成喷嘴，规则/参数/数据变化即作废。"""
import pytest

from src.business import pipeline, rules, validation
from src.business.pipeline import load_saved, resume_analyze
from src.business.rules import rules_version
from tests.factories import clean_conditions


def test_full_run_emits_checkpoint_per_nozzle():
    snapshots = []
    result, checkpoint = resume_analyze(clean_conditions(), 0.08, persist=snapshots.append)
    nozzles = sorted({row["nozzle"] for row in result["rows"]})
    assert len(snapshots) == len(nozzles)
    assert set(checkpoint["nozzles"]) == set(nozzles)
    assert checkpoint["rules_version"] == rules_version()
    assert checkpoint["xi"] == 0.08


def test_resume_skips_already_judged_nozzles(monkeypatch):
    rows = clean_conditions()
    full_result, full_checkpoint = resume_analyze(rows, 0.08)

    # 中断在第 4 支喷嘴完成后。
    crash_at = 4
    snapshots = []

    class _Boom(Exception):
        pass

    def persist_then_crash(snapshot):
        snapshots.append(snapshot)
        if len(snapshot["nozzles"]) == crash_at:
            raise _Boom()

    with pytest.raises(_Boom):
        resume_analyze(rows, 0.08, persist=persist_then_crash)
    partial = snapshots[-1]
    assert len(partial["nozzles"]) == crash_at

    recomputed = []
    original = validation.run_blind

    def tracking(runs, xi, median, iqr, active, full_scaled, saved=None, on_nozzle=None):
        def observe(nozzle, evidence):
            recomputed.append(nozzle)
            if on_nozzle:
                on_nozzle(nozzle, evidence)
        return original(runs, xi, median, iqr, active, full_scaled=full_scaled,
                        saved=saved, on_nozzle=observe)

    monkeypatch.setattr(pipeline, "run_blind", tracking)
    resumed_result, resumed_checkpoint = resume_analyze(rows, 0.08, checkpoint=partial)

    total = len(full_checkpoint["nozzles"])
    assert len(recomputed) == total - crash_at
    assert set(recomputed).isdisjoint(partial["nozzles"])
    assert resumed_result["summary"] == full_result["summary"]
    assert resumed_checkpoint == full_checkpoint


def test_xi_change_invalidates_checkpoint():
    rows = clean_conditions()
    _result, checkpoint = resume_analyze(rows, 0.08)
    assert load_saved(checkpoint, 0.1, checkpoint["checksum"]) is None
    assert load_saved(checkpoint, 0.08, checkpoint["checksum"]) == checkpoint["nozzles"]


def test_rules_change_invalidates_checkpoint(monkeypatch):
    rows = clean_conditions()
    _result, checkpoint = resume_analyze(rows, 0.08)
    monkeypatch.setitem(rules.RULES, "min_trials", 99)
    assert load_saved(checkpoint, 0.08, checkpoint["checksum"]) is None


def test_checksum_change_invalidates_checkpoint():
    rows = clean_conditions()
    _result, checkpoint = resume_analyze(rows, 0.08)
    assert load_saved(checkpoint, 0.08, "different-checksum") is None


def test_resume_with_empty_checkpoint_starts_fresh(monkeypatch):
    rows = clean_conditions()
    recomputed = []
    original = validation.run_blind

    def tracking(runs, xi, median, iqr, active, full_scaled, saved=None, on_nozzle=None):
        def observe(nozzle, evidence):
            recomputed.append(nozzle)
            if on_nozzle:
                on_nozzle(nozzle, evidence)
        return original(runs, xi, median, iqr, active, full_scaled=full_scaled,
                        saved=saved, on_nozzle=observe)

    monkeypatch.setattr(pipeline, "run_blind", tracking)
    resume_analyze(rows, 0.08, checkpoint=None)
    assert len(recomputed) == len({row["nozzle"] for row in rows})
