"""Reproducible evaluation runner for DisputeIQ (No-Memory vs Win-Rate Rule vs Hindsight).

Usage:
    backend\\.venv\\Scripts\\python.exe scripts/run_evaluation.py
    backend\\.venv\\Scripts\\python.exe scripts/run_evaluation.py --limit 12 --pace-seconds 6.5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.services.data_generator import DEFAULT_SEED, generate_all_datasets
from app.services.evaluation_service import run_full_evaluation


async def _run(seed: int, limit: int, pace_seconds: float, output_path: Path) -> int:
    get_settings.cache_clear()
    settings = get_settings()

    if not settings.groq_api_key or settings.groq_api_key.startswith("your_"):
        print("GROQ_API_KEY is required in .env to run live evaluation.", file=sys.stderr)
        return 1
    if not settings.hindsight_api_key or settings.hindsight_api_key.startswith("your_"):
        print("HINDSIGHT_API_KEY is required in .env to run live evaluation.", file=sys.stderr)
        return 1

    datasets = generate_all_datasets(seed=seed)
    seed_history = datasets["seed_history"]
    unseen_cases = datasets["unseen_eval"][:limit]

    print(
        f"Running evaluation on {len(unseen_cases)} unseen cases "
        f"(seed={seed}, model={settings.groq_model}, pace={pace_seconds}s)..."
    )
    results = await run_full_evaluation(
        seed_history=seed_history,
        unseen_cases=unseen_cases,
        settings=settings,
        pace_seconds=pace_seconds,
        seed=seed,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("\n=== Measured Evaluation Results ===")
    for m in results["methods"]:
        adapt = (
            f"{m['cases_to_adapt_after_shift']} cases"
            if m["cases_to_adapt_after_shift"] is not None
            else "N/A"
        )
        print(
            f"- {m['method']}: action_acc={m['action_accuracy']*100:.1f}%, "
            f"ev_exact={m['evidence_exact_match_rate']*100:.1f}%, "
            f"ev_recall={m['evidence_recall']*100:.1f}%, "
            f"net_inr=INR {m['net_recovered_inr']:,} / {m['oracle_net_recovered_inr']:,}, "
            f"adapt={adapt}"
        )
    print(f"\nSaved results to {output_path}")
    return 0


def main() -> int:
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Run DisputeIQ unseen-cases evaluation.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--limit",
        type=int,
        default=36,
        help="Number of unseen cases to evaluate (default: 36, min recommended: 30).",
    )
    parser.add_argument(
        "--pace-seconds",
        type=float,
        default=6.5,
        help="Delay between Groq calls to stay within free-tier 10 RPM (default: 6.5s).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BACKEND_DIR / "data" / "evaluation_results.json",
    )
    args = parser.parse_args()
    return asyncio.run(_run(args.seed, args.limit, args.pace_seconds, args.output))


if __name__ == "__main__":
    raise SystemExit(main())
