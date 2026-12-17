"""Demo reset and learning timeline API routes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.security import require_demo_access
from app.db.init_db import create_tables, seed_database, sync_seed_history_to_hindsight
from app.db.session import get_db_session
from app.services.change_detector import get_learning_timeline, refresh_rule_shift_alerts
from app.services.data_generator import DEFAULT_SEED

router = APIRouter(prefix="/api", tags=["demo-and-timeline"])


class DemoResetRequest(BaseModel):
    """Options for resetting the demo environment."""

    seed: int = DEFAULT_SEED
    sync_hindsight: bool = True
    scope_id: str = "demo"


DEFAULT_EVAL_PATH = Path(__file__).resolve().parents[2] / "data" / "evaluation_results.json"


@router.get("/evaluation")
async def read_evaluation_results() -> dict[str, Any]:
    """Return measured Phase 6 evaluation results from disk if available (never hardcoded)."""
    eval_path = Path(os.getenv("EVALUATION_RESULTS_PATH", str(DEFAULT_EVAL_PATH)))
    if not eval_path.exists():
        return {
            "available": False,
            "results": None,
            "message": (
                "No measured evaluation file found yet. Run scripts/run_evaluation.py "
                "in Phase 6 to generate reproducible comparison metrics."
            ),
        }
    try:
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        return {"available": True, "results": data, "message": None}
    except Exception as exc:
        return {
            "available": False,
            "results": None,
            "message": f"Failed to read evaluation results: {exc}",
        }


@router.get("/timeline")
async def read_learning_timeline(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return chronological outcomes by bank and detected rule-shift explanations."""
    return await get_learning_timeline(session)


@router.post("/demo/reset", dependencies=[Depends(require_demo_access)])
async def reset_demo_state(
    body: DemoResetRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Reset PostgreSQL demo disputes and optionally re-seed the Hindsight demo bank."""
    req = body or DemoResetRequest()
    await create_tables()
    seed_summary = await seed_database(session, seed=req.seed, reset=True)
    shifts = await refresh_rule_shift_alerts(session)

    hindsight_synced = False
    retained_count = 0
    degraded_reason: str | None = None

    if req.sync_hindsight:
        sync_res = await sync_seed_history_to_hindsight(
            session,
            scope_id=req.scope_id,
            reset_bank=True,
        )
        hindsight_synced = bool(sync_res["hindsight_synced"])
        retained_count = int(sync_res["retained_count"])
        degraded_reason = sync_res["degraded_reason"]

    return {
        "status": "reset_complete",
        "seed_summary": seed_summary,
        "rule_shifts_detected": len(shifts),
        "hindsight_synced": hindsight_synced,
        "hindsight_retained_count": retained_count,
        "degraded_reason": degraded_reason,
    }
