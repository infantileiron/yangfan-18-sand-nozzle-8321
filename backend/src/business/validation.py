"""同喷嘴整组留验（grouped holdout）的盲验。

每支喷嘴轮流整体留验：缩放、OPTICS 聚类与标样（medoid）只在其余喷嘴的
试带上拟合，再用该口径对留验试带逐张判工况。喷嘴的归并结论只能来自
这里的盲验证据；找不到可信工况、留验试带失稳或两个工况都说得通时，
一律给“留待复跑”。
"""
import numpy as np

from .density import fit_clusters, medoid
from .rules import (
    AMBIGUITY_MARGIN,
    FEATURES,
    HOLDOUT,
    MIN_TRIALS,
    NOISE_DISTANCE,
    REASON_LABELS,
    RERUN,
    VALIDATED,
    rules_version,
)
from .tracks import apply_scaling, scale_rows

VERDICT_LABELS = {
    VALIDATED: "盲验通过，可按工况归并",
    RERUN: "留待复跑",
}


def _matrix(runs):
    return np.asarray([[row[key] for key in FEATURES] for row in runs], dtype=float)


def _ordered_clusters(vectors, rows_for_ordering, clusters):
    """按簇内线宽中位数、再按首条试带编号排序，保证工况编号可复现。

    索引均为 ``vectors`` 行号；折内调用时传入的是训练子集与子集行。
    """
    ordered = sorted(clusters, key=lambda label: (
        float(np.median([rows_for_ordering[index]["line_mm"] for index in clusters[label]])),
        rows_for_ordering[clusters[label][0]]["sample_id"],
    ))
    return [(label, clusters[label], medoid(vectors, clusters[label])) for label in ordered]


def build_context(runs, scaled, xi):
    """整批试带拟合一次，作为工况编号与折内标样映射的基准。"""
    _labels, clusters = fit_clusters(scaled, xi)
    ordered = _ordered_clusters(scaled, runs, clusters)
    codes = {label: f"工况-{number:02}" for number, (label, _members, _medoid) in enumerate(ordered, 1)}
    return {
        "xi": xi,
        "ordered": ordered,
        "codes": codes,
        "condition_codes": [codes[label] for label, _members, _medoid in ordered],
        "medoid_vectors": np.asarray([scaled[medoid_index] for _label, _members, medoid_index in ordered]),
    }


def _finish(record, reason):
    record["reason"] = reason
    record["reason_label"] = REASON_LABELS[reason]
    if reason == "validated":
        record["verdict"] = VALIDATED
        record["verdict_label"] = VERDICT_LABELS[VALIDATED]
    return record


def _blank_record(nozzle, runs, indices):
    return {
        "nozzle": nozzle,
        "trials": len(indices),
        "verdict": RERUN,
        "verdict_label": VERDICT_LABELS[RERUN],
        "reason": None,
        "reason_label": None,
        "condition": None,
        "blind_reference": None,
        "nearest_condition": None,
        "margin": None,
        "missing_conditions": [],
        "noise_samples": [],
        "blind_samples": [runs[index]["sample_id"] for index in indices],
        "distances": [],
    }


def validate_nozzle(nozzle, runs, full_fit, median, iqr, active):
    """对单支喷嘴执行整组留验盲验，返回可 JSON 序列化的证据记录。

    ``median/iqr/active`` 为整批试带的稳健缩放口径，仅用于把折内标样
    映射回整批工况；留验试带本身只用折内（未见过该喷嘴的）口径变换。
    """
    indices = [index for index, row in enumerate(runs) if row["nozzle"] == nozzle]
    training = [index for index in range(len(runs)) if index not in indices]
    matrix = _matrix(runs)
    record = _blank_record(nozzle, runs, indices)
    full_vectors = (matrix[:, active] - median[active]) / iqr[active]

    if len(indices) < MIN_TRIALS:
        return _finish(record, "insufficient_trials")

    # 只在未留验的试带上定缩放与聚类。
    fold_scaled, fold_median, fold_iqr, fold_active = scale_rows(matrix[training])
    try:
        _labels, fold_clusters = fit_clusters(fold_scaled, full_fit["xi"])
    except ValueError:
        return _finish(record, "training_unavailable")

    fold_rows = [runs[index] for index in training]
    fold_ordered = _ordered_clusters(fold_scaled, fold_rows, fold_clusters)
    fold_medoid_global = [training[local_medoid] for _label, _members, local_medoid in fold_ordered]
    fold_medoid_vectors = np.asarray([
        fold_scaled[local_medoid] for _label, _members, local_medoid in fold_ordered
    ])

    # 折内标样 -> 整批工况：统一到整批缩放空间后比较标样向量。
    # 映射本身也要通过同样的双工况裕量检验，映射不可信即视为无可信工况。
    mapped = []
    for global_index, vector in zip(fold_medoid_global, fold_medoid_vectors):
        gaps = np.linalg.norm(full_fit["medoid_vectors"] - full_vectors[global_index], axis=1)
        gap_order = np.argsort(gaps)
        first, second = int(gap_order[0]), int(gap_order[1])
        d1, d2 = float(gaps[first]), float(gaps[second])
        mapped.append({
            "fold_medoid_id": runs[global_index]["sample_id"],
            "condition": full_fit["condition_codes"][first],
            "vector": vector,
            "mapping_margin": round((d2 - d1) / d2, 4) if d2 > 0 else None,
        })
    if any(item["mapping_margin"] is None or item["mapping_margin"] < AMBIGUITY_MARGIN for item in mapped):
        return _finish(record, "training_unavailable")

    # 可信折必须为“该喷嘴在整批拟合中所属工况”保留至少一个对应簇：
    # 其同工况标样若在折内消失，留验试带只会被幸存簇静默吸收，
    # 无法证明它属于某个真实工况。其余与本喷嘴无关的工况允许缺失。
    target_labels = {
        full_fit["codes"][label]
        for label, members, _medoid in full_fit["ordered"]
        if any(runs[index]["nozzle"] == nozzle for index in members)
    }
    covered = {item["condition"] for item in mapped}
    missing = sorted(target_labels - covered)
    record["missing_conditions"] = missing
    if missing:
        return _finish(record, "training_unavailable")

    # 留验试带只用折内口径变换，再与折内标样比较。
    held_scaled = apply_scaling(matrix[indices], fold_median, fold_iqr, fold_active)
    distances = np.linalg.norm(held_scaled[:, None, :] - fold_medoid_vectors[None, :, :], axis=2)
    gap_order = np.argsort(distances, axis=1)
    nearest_order = gap_order[:, 0]
    first_gap = distances[np.arange(len(indices)), nearest_order]
    second_gap = distances[np.arange(len(indices)), gap_order[:, 1]] if gap_order.shape[1] > 1 else None

    assigned_conditions = []
    ambiguous = False
    margins = []
    for row_order, sample_index in enumerate(indices):
        nearest = mapped[int(nearest_order[row_order])]
        d1 = float(first_gap[row_order])
        d2 = float(second_gap[row_order]) if second_gap is not None else None
        second = mapped[int(gap_order[row_order, 1])] if d2 is not None else None
        is_ambiguous = d2 is not None and d1 >= (1.0 - AMBIGUITY_MARGIN) * d2
        if d2 is not None and d2 > 0:
            margins.append((d2 - d1) / d2)
        ambiguous = ambiguous or is_ambiguous
        record["distances"].append({
            "sample_id": runs[sample_index]["sample_id"],
            "nearest_condition": nearest["condition"],
            "nearest_reference": nearest["fold_medoid_id"],
            "nearest_distance": round(d1, 4),
            "second_condition": second["condition"] if second else None,
            "second_distance": round(d2, 4) if d2 is not None else None,
            "is_noise": d1 > NOISE_DISTANCE,
            "is_ambiguous": is_ambiguous,
        })
        if d1 <= NOISE_DISTANCE:
            assigned_conditions.append(nearest["condition"])
        else:
            record["noise_samples"].append(runs[sample_index]["sample_id"])

    record["nearest_condition"] = record["distances"][0]["nearest_condition"]
    record["margin"] = round(float(min(margins)), 4) if margins else None

    if record["noise_samples"]:
        return _finish(record, "held_out_noise")
    if ambiguous:
        return _finish(record, "ambiguous_conditions")
    if len(set(assigned_conditions)) > 1:
        return _finish(record, "split_conditions")

    record["condition"] = assigned_conditions[0]
    record["blind_reference"] = mapped[int(nearest_order[0])]["fold_medoid_id"]
    return _finish(record, "validated")


def run_blind(runs, xi, median, iqr, active, full_scaled, saved=None, on_nozzle=None):
    """逐支喷嘴盲验，支持同规则版本下的断点续跑。

    ``saved`` 为已完成喷嘴的 {nozzle: 证据记录}；规则版本、xi 或数据
    校验和不一致时由调用方置空，本函数即从头开始，绝不复用旧证据。
    """
    context = build_context(runs, full_scaled, xi)
    nozzles = sorted({row["nozzle"] for row in runs})
    completed = dict(saved or {})
    for nozzle in nozzles:
        if nozzle not in completed:
            completed[nozzle] = validate_nozzle(nozzle, runs, context, median, iqr, active)
            if on_nozzle is not None:
                on_nozzle(nozzle, completed[nozzle])
    return {
        "rules_version": rules_version(),
        "holdout": HOLDOUT,
        "xi": xi,
        "nozzles": [completed[nozzle] for nozzle in nozzles],
    }
