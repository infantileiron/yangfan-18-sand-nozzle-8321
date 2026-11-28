"""归并判定规则的唯一事实来源与规则版本。

盲验、缩放、聚类、标样选择与签审门禁都只能引用这里的常量，
避免同一阈值在多处漂移。规则内容变化时 ``rules_version`` 必然变化，
旧规则下的放行与盲验断点即判失效。
"""
import hashlib
import json

# 参与缩放与聚类的轨迹指标，顺序即特征向量顺序。
FEATURES = ("line_mm", "skip_pct", "offset_mm", "mass_g")

# 单批试带规模限制。
MIN_ROWS = 30
MAX_ROWS = 1600

# OPTICS 密度聚类参数（与 profile 口径一致）。
OPTICS_MIN_SAMPLES = 6
OPTICS_MIN_CLUSTER_SIZE = 12
OPTICS_MAX_EPS = 1.2

# xi 参数允许区间（每批计算单仍可在区间内调整）。
XI_MIN = 0.03
XI_MAX = 0.3
XI_DEFAULT = 0.08

# 喷嘴进入归并候选所需的最少留验试带数。
MIN_TRIALS = 3

# 留验试带到最近标样的距离超过该值即视为噪声（与 OPTICS 最大邻域一致）。
NOISE_DISTANCE = OPTICS_MAX_EPS

# 最近两个工况的距离差小于该相对裕量时，认为两个工况都说得通。
AMBIGUITY_MARGIN = 0.15

# 留验方式：同一喷嘴的整组试带整体留验。
HOLDOUT = "grouped_by_nozzle"

# 判定结论。
VALIDATED = "validated"
RERUN = "rerun"

# 复跑原因码与交接单上展示的中文说明。
REASON_LABELS = {
    "validated": "盲验通过：留验试带一致落入同一工况",
    "insufficient_trials": "留验试带不足 3 条，无法盲验，留待复跑",
    "training_unavailable": "去除该喷嘴后无法重建其所属工况，找不到可信工况，留待复跑",
    "held_out_noise": "留验试带落入噪声或超出最大邻域距离，留待复跑",
    "split_conditions": "留验试带分散到多个工况，留待复跑",
    "ambiguous_conditions": "两个工况距离接近、均说得通，留待复跑",
}

# 规则指纹的规范化内容。调整任何判定口径都必须反映在这里。
RULES = {
    "holdout": HOLDOUT,
    "scaling": "robust_iqr",
    "features": list(FEATURES),
    "row_limits": {"min": MIN_ROWS, "max": MAX_ROWS},
    "optics": {
        "min_samples": OPTICS_MIN_SAMPLES,
        "min_cluster_size": OPTICS_MIN_CLUSTER_SIZE,
        "max_eps": OPTICS_MAX_EPS,
    },
    "xi_range": {"min": XI_MIN, "max": XI_MAX, "default": XI_DEFAULT},
    "min_trials": MIN_TRIALS,
    "noise_distance": NOISE_DISTANCE,
    "ambiguity_margin": AMBIGUITY_MARGIN,
    "verdicts": [VALIDATED, RERUN],
    "reasons": sorted(REASON_LABELS),
}


def rules_version() -> str:
    """当前判定规则的短指纹，写入盲验证据、断点和签审记录。"""
    payload = json.dumps(RULES, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
