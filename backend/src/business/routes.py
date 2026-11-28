from fastapi import APIRouter, HTTPException

from src.business.gate import current_version
from src.business.rules import rules_version
from src.config.settings import Session
from src.services.runs import require

router = APIRouter()


@router.get("/domain/nozzle-consolidation/{run_id}")
def consolidation_plan(run_id: str):
    """返回每支喷嘴的整组留验盲验证据与归并处置摘要。"""
    with Session() as db:
        run = require(db, run_id)
        if run.status != "succeeded" or not run.result:
            raise HTTPException(409, "工况提取完成后才能生成归并单。")
        handoff = run.result["handoff"]
        version = rules_version()
        return {
            "run_id": run_id,
            "conditions": run.result["conditions"],
            "rules_version": handoff.get("rules_version"),
            "current_rules_version": version,
            "rules_current": current_version(run.result) == version,
            "holdout": handoff.get("holdout"),
            "blind_verification": handoff.get("blind_verification"),
            "representatives": handoff["representatives"],
            "recommendations": handoff["recommendations"],
        }
