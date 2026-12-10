"""
Phase 12 Production / Controlled Pilot Startup Entry Point.

Performs pre-flight environment, secret hygiene, SQLite integrity, safe schema migration,
and isolated temp directory cleanup before launching Streamlit on the configured host/port.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

# Ensure project root is on sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import app.config as config
from app.database.connection import get_db_session
from app.database.init_db import init_database


def run_preflight_checks(strict_pilot: bool = False) -> bool:
    """Validate environment config, database integrity, migrations, and storage permissions."""
    print(f"[PREFLIGHT] Environment={config.APP_ENV} | Storage={config.STORAGE_DIR}")

    if strict_pilot and config.APP_ENV.lower() in {"pilot", "production"}:
        if config.SECRET_KEY == config._DEFAULT_DEV_SECRET:
            raise RuntimeError("PREFLIGHT BLOCKED: SECRET_KEY must be overridden outside development.")
        if not os.getenv("DEFAULT_OFFICER_PASSWORD"):
            print("[PREFLIGHT WARN] DEFAULT_OFFICER_PASSWORD env var unset (existing DB users unaffected).")

    # Clean leftover isolated temporary artifacts from interrupted runs
    if config.TEMP_PROCESSING_DIR.exists():
        for item in config.TEMP_PROCESSING_DIR.iterdir():
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
    config.TEMP_PROCESSING_DIR.mkdir(parents=True, exist_ok=True)

    # Apply safe additive schema migrations cleanly (never recreates DB)
    ok = init_database()
    if not ok:
        raise RuntimeError("Database initialization/migration failed during preflight.")

    # Verify DB health
    with get_db_session() as session:
        if config.DATABASE_URL.startswith("sqlite"):
            integ = session.execute(text("PRAGMA integrity_check;")).scalar()
            fk = session.execute(text("PRAGMA foreign_keys;")).scalar()
            print(f"[PREFLIGHT] SQLite integrity={integ}, foreign_keys={fk}")
            if str(integ).lower() != "ok":
                raise RuntimeError(f"SQLite integrity_check failed: {integ}")
        else:
            session.execute(text("SELECT 1;"))
            print("[PREFLIGHT] External RDBMS connectivity verified.")

    db_eval = config.get_database_architecture_assessment()
    print(f"[PREFLIGHT] DB Architecture Assessment: {db_eval['backend']} ({db_eval['status']})")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlled Pilot Startup Runner")
    parser.add_argument("--host", default=os.getenv("STREAMLIT_SERVER_ADDRESS", "127.0.0.1"))
    parser.add_argument("--port", default=os.getenv("STREAMLIT_SERVER_PORT", "8501"))
    parser.add_argument("--preflight-only", action="store_true", help="Run preflight checks & migrations and exit.")
    parser.add_argument("--strict-pilot", action="store_true", help="Fail preflight if dev SECRET_KEY is active in pilot/prod.")
    args = parser.parse_args()

    run_preflight_checks(strict_pilot=args.strict_pilot)
    if args.preflight_only:
        print("[PREFLIGHT] All checks passed. Ready for launch.")
        return 0

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(BASE_DIR / "app" / "main.py"),
        "--server.address",
        str(args.host),
        "--server.port",
        str(args.port),
        "--server.headless",
        "true",
        "--server.enableCORS",
        "false",
        "--server.enableXsrfProtection",
        "true",
    ]
    print(f"[LAUNCH] Starting portal at http://{args.host}:{args.port} ...")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
