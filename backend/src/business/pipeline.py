"""支持中断续跑的盲验执行。

同一规则版本（rules_version + xi + 输入校验和一致）下，中断后只补算
未完成的喷嘴；任一前提变化则丢弃旧断点从头盲验。已判完喷嘴的证据
原样复用，绝不重算。
"""
from .density import fit_clusters
from .rules import rules_version
from .tracks import prepare_full
from .validation import run_blind
from .worklist import RETRY, assign_tracks, consolidation
from src.utils.csv_data import digest


def _checksum(runs):
    return digest(runs)


def load_saved(checkpoint, parameter, checksum):
    """断点可用时返回已完成喷嘴字典，否则返回 None（从头盲验）。"""
    if not checkpoint:
        return None
    if checkpoint.get("rules_version") != rules_version():
        return None
    if float(checkpoint.get("xi", -1)) != float(parameter):
        return None
    if checkpoint.get("checksum") != checksum:
        return None
    return checkpoint.get("nozzles") or None


def resume_analyze(rows, parameter, checkpoint=None, persist=None):
    """执行可续跑的完整分析。

    ``persist(snapshot)`` 每完成一支喷嘴回调一次，由调用方落库；
    返回与 :func:`src.business.algorithm.analyze` 同构的结果及最终断点。
    """
    runs, scaled, conditions, features, median, iqr, active = prepare_full(rows)
    labels, clusters = fit_clusters(scaled, parameter)
    output = assign_tracks(runs, scaled, labels, clusters)
    checksum = _checksum(runs)
    saved = load_saved(checkpoint, parameter, checksum)

    progress = dict(saved or {})

    def store(nozzle, evidence):
        progress[nozzle] = evidence
        if persist is not None:
            persist({
                "rules_version": rules_version(),
                "xi": parameter,
                "checksum": checksum,
                "nozzles": dict(progress),
            })

    blind = run_blind(runs, parameter, median, iqr, active,
                      full_scaled=scaled, saved=saved, on_nozzle=store)
    final_checkpoint = {
        "rules_version": blind["rules_version"],
        "xi": parameter,
        "checksum": checksum,
        "nozzles": {item["nozzle"]: item for item in blind["nozzles"]},
    }
    handoff = consolidation(output, blind)
    retries = sum(track["decision"] == RETRY for track in output)
    validated = sum(item["action"] == "可按工况归并" for item in handoff["recommendations"])
    result = {
        "summary": (
            f"{len(output)} 条试带提取为 {len(clusters)} 个工况，{retries} 条噪声复跑；"
            f"整组留验盲验覆盖 {len(blind['nozzles'])} 支喷嘴，{validated} 支通过、"
            f"{len(blind['nozzles']) - validated} 支留待复跑。"
        ),
        "rows": output,
        "conditions": conditions,
        "features": features,
        "handoff": handoff,
        "rules_version": blind["rules_version"],
        "metrics": [
            {"label": "有效工况", "value": len(clusters)},
            {"label": "噪声复跑条数", "value": retries},
            {"label": "盲验通过喷嘴", "value": validated},
            {"label": "盲验留待复跑喷嘴", "value": len(blind["nozzles"]) - validated},
        ],
        "notes": [
            "工况编号对应本次试带，跨批请按标样及测试条件对照。",
            "噪声样本的标样距离仅用于复跑诊断。",
            "归并建议以整组留验盲验为准；留验试带未见的缩放、聚类与标样才参与判定。",
        ],
    }
    return result, final_checkpoint
