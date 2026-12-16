"""CLI script to initialize PostgreSQL tables and load deterministic DisputeIQ data.

Usage:
    backend\\.venv\\Scripts\\python.exe scripts/seed_db.py
    backend\\.venv\\Scripts\\python.exe scripts/seed_db.py --reset
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.init_db import create_tables, seed_database
from app.db.session import get_session_factory
from app.services.data_generator import DEFAULT_SEED


async def _run(seed: int, reset: bool) -> dict[str, int]:
    await create_tables()
    factory = get_session_factory()
    async with factory() as session:
        return await seed_database(session, seed=seed, reset=reset)


def main() -> int:
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Seed DisputeIQ PostgreSQL database.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Random seed (default: 42)")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing disputes, decision runs, and alerts before seeding.",
    )
    args = parser.parse_args()

    result = asyncio.run(_run(seed=args.seed, reset=args.reset))
    print(f"Database seed summary: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
