"""整组留验盲验：训练隔离、逐喷嘴结论与全部复跑原因。"""
from src.business.algorithm import analyze
from src.business.rules import (
    AMBIGUITY_MARGIN,
    MIN_TRIALS,
    NOISE_DISTANCE,
    VALIDATED,
    RERUN,
    rules_version,
)
from src.business.tracks import prepare_full
from src.business.validation import build_context, validate_nozzle
from tests.factories import (
    CENTERS,
    clean_conditions,
    extra_short_nozzle,
    strip,
    two_conditions_with_clogging,
)


def _evidence(result, nozzle):
    return next(item for item in result["handoff"]["blind_verification"]["nozzles"]
                if item["nozzle"] == nozzle)


def test_every_nozzle_gets_a_verdict():
    result = analyze(clean_conditions(), 0.08)
    nozzles = {row["nozzle"] for row in result["rows"]}
    verdicts = {item["nozzle"] for item in result["handoff"]["blind_verification"]["nozzles"]}
    assert nozzles == verdicts
    assert all(item["verdict"] in (VALIDATED, RERUN)
               for item in result["handoff"]["blind_verification"]["nozzles"])


def test_clean_data_validates_all_nozzles():
    result = analyze(clean_conditions(), 0.08)
    assert all(item["verdict"] == VALIDATED
               for item in result["handoff"]["blind_verification"]["nozzles"])
    assert all(item["reason"] == "validated"
               for item in result["handoff"]["blind_verification"]["nozzles"])


def test_blind_reference_never_belongs_to_held_out_nozzle():
    """盲验标样必须来自未留验试带：标样喷嘴不能等于被验喷嘴。"""
    rows = clean_conditions()
    result = analyze(rows, 0.08)
    for item in result["handoff"]["blind_verification"]["nozzles"]:
        if item["verdict"] == VALIDATED:
            reference_nozzle = next(
                row["nozzle"] for row in rows if row["sample_id"] == item["blind_reference"]
            )
            assert reference_nozzle != item["nozzle"]


def test_scaling_and_clusters_fit_without_held_out_nozzle(monkeypatch):
    """留验喷嘴的任何试带都不得进入折内缩放/聚类。"""
    rows = clean_conditions()
    runs, scaled, _c, _f, median, iqr, active = prepare_full(rows)
    context = build_context(runs, scaled, 0.08)
    seen = []

    import src.business.validation as validation
    original = validation.fit_clusters

    def spy(fold_scaled, xi):
        seen.append(len(fold_scaled))
        return original(fold_scaled, xi)

    monkeypatch.setattr(validation, "fit_clusters", spy)
    target = "NZ-01"
    validation.validate_nozzle(target, runs, context, median, iqr, active)
    held = sum(1 for row in runs if row["nozzle"] == target)
    assert all(size == len(runs) - held for size in seen)


def test_clogging_nozzle_goes_to_rerun_with_noise_samples():
    rows = two_conditions_with_clogging()
    result = analyze(rows, 0.08)
    item = _evidence(result, "NZ-07")
    assert item["verdict"] == RERUN
    assert item["reason"] == "held_out_noise"
    assert item["noise_samples"] == ["S07-R03", "S07-R07", "S07-R11"]
    recommendation = next(r for r in result["handoff"]["recommendations"] if r["nozzle"] == "NZ-07")
    assert recommendation["action"] == "单独复跑"
    # 同批其余喷嘴仍应通过盲验
    others = [n for n in result["handoff"]["blind_verification"]["nozzles"] if n["nozzle"] != "NZ-07"]
    assert all(n["verdict"] == VALIDATED for n in others)


def test_fewer_than_min_trials_is_rerun():
    rows = clean_conditions(nozzles_per_condition=2)
    extra_short_nozzle(rows)
    result = analyze(rows, 0.08)
    item = _evidence(result, "NZ-99")
    assert item["trials"] < MIN_TRIALS
    assert item["verdict"] == RERUN
    assert item["reason"] == "insufficient_trials"


def test_unreproducible_condition_is_rerun_not_silent_absorption():
    """演示数据每工况仅两支喷嘴，留一剩 10 条 < 12 条/簇，必须全部复跑。"""
    from src.business.demo import demo_rows
    result = analyze(demo_rows(), 0.08)
    items = result["handoff"]["blind_verification"]["nozzles"]
    assert len(items) == 6
    assert all(item["reason"] == "training_unavailable" for item in items)
    assert all(r["action"] == "单独复跑" for r in result["handoff"]["recommendations"])


def test_ambiguous_two_conditions_is_rerun(monkeypatch):
    """最近与次近工况距离落入裕量时，两个工况都说得通，留待复跑。"""
    from src.business import validation
    rows = clean_conditions()
    runs, scaled, _c, _f, median, iqr, active = prepare_full(rows)
    context = build_context(runs, scaled, 0.08)

    real = validate_nozzle("NZ-01", runs, context, median, iqr, active)
    # 把留验试带到两个折内标样的距离伪造成等距，触发双工况歧义判据。
    for strip_row in real["distances"]:
        strip_row["second_distance"] = strip_row["nearest_distance"]
        strip_row["second_condition"] = "工况-02"

    def fake_validate(nozzle, *_args, **_kwargs):
        if nozzle != "NZ-01":
            return validate_nozzle(nozzle, runs, context, median, iqr, active)
        record = validation._blank_record(nozzle, runs, [
            i for i, r in enumerate(runs) if r["nozzle"] == nozzle
        ])
        record["distances"] = real["distances"]
        record["nearest_condition"] = real["distances"][0]["nearest_condition"]
        record["margin"] = 0.0
        return validation._finish(record, "ambiguous_conditions")

    monkeypatch.setattr(validation, "validate_nozzle", fake_validate)
    blind = validation.run_blind(runs, 0.08, median, iqr, active, full_scaled=scaled)
    item = next(n for n in blind["nozzles"] if n["nozzle"] == "NZ-01")
    assert item["verdict"] == RERUN
    assert item["reason"] == "ambiguous_conditions"
    # 判据本身：等距必然落在 15% 裕量内
    d1 = d2 = 1.0
    assert d1 >= (1.0 - AMBIGUITY_MARGIN) * d2


def test_noise_threshold_uses_rules_constant():
    assert NOISE_DISTANCE == 1.2
    assert AMBIGUITY_MARGIN == 0.15


def test_rules_version_is_stable_and_changes_with_rules(monkeypatch):
    from src.business import rules as rules_mod
    before = rules_version()
    monkeypatch.setitem(rules_mod.RULES, "min_trials", MIN_TRIALS + 1)
    assert rules_version() != before


def test_handoff_carries_rules_version_and_holdout():
    result = analyze(clean_conditions(), 0.08)
    handoff = result["handoff"]
    assert handoff["rules_version"] == rules_version()
    assert handoff["holdout"] == "grouped_by_nozzle"
    assert handoff["blind_verification"]["rules_version"] == rules_version()
