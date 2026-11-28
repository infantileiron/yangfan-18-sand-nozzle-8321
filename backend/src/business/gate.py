"""交接签入门禁：归并建议必须有当前规则下的盲验证据。

判定规则更新后 ``rules_version`` 变化，旧的放行结果一律失效：
- 签发（approve）时逐条核对所选试带，任一喷嘴缺少当前规则的盲验
  通过证据即拒绝；
- hold 不被门禁限制（留待复跑本身就是允许的处置）；
- 已签发交接单在规则版本漂移后停止下载，需按新规则重跑重签。
"""
from .rules import VALIDATED, rules_version


class GateError(ValueError):
    """门禁不通过，message 可直接返回给复核员。"""


def current_version(result):
    return (result or {}).get("rules_version") or (result or {}).get("handoff", {}).get("rules_version")


def evidence_by_nozzle(result):
    blind = ((result or {}).get("handoff") or {}).get("blind_verification") or {}
    return {item["nozzle"]: item for item in blind.get("nozzles", [])}


def assert_current_rules(result):
    if current_version(result) != rules_version():
        raise GateError(
            "判定规则已更新，旧放行结果失效。请按当前规则重新提交盲验计算后再签入交接单。"
        )


def gate_review(result, decision, samples):
    """返回可写入签审记录的当前规则版本；不通过时抛 :class:`GateError`。"""
    version = rules_version()
    assert_current_rules(result)
    if decision != "approve":
        return version
    if not samples:
        raise GateError("签发至少需要勾选一条结果。")
    rows = result["rows"]
    nozzle_of_sample = {row["sample_id"]: row["nozzle"] for row in rows}
    evidence = evidence_by_nozzle(result)
    selected_nozzles = sorted({nozzle_of_sample[sample] for sample in samples})
    blocked = []
    for nozzle in selected_nozzles:
        item = evidence.get(nozzle)
        if item is None or item.get("verdict") != VALIDATED:
            blocked.append(nozzle)
    if blocked:
        raise GateError(
            "以下喷嘴缺少当前规则下的盲验通过证据，不能签入交接单，请留待复跑："
            + "、".join(blocked)
        )
    return version


def handoff_is_current(result, review):
    """下载交接单前确认签审规则版本仍是当前版本。"""
    return bool(review) and getattr(review, "rules_version", None) == rules_version() \
        and current_version(result) == rules_version()
