"""Pala V2 Phase 0 minimal FastAPI backend."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT_DIR / "backend" / "data" / "pala.sqlite3"
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost",
    "capacitor://localhost",
]


def get_db_path() -> Path:
    raw = os.getenv("PALA_DB_PATH", "").strip()
    if not raw:
        return DEFAULT_DB_PATH
    p = Path(raw)
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def get_cors_origins() -> list[str]:
    raw = os.getenv("PALA_CORS_ORIGINS", "").strip()
    if not raw:
        return DEFAULT_CORS_ORIGINS
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def check_sqlite(db_path: Path) -> tuple[bool, str | None]:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db_path, timeout=2.0)) as conn:
            row = conn.execute("SELECT 1").fetchone()
        return (row == (1,), None if row == (1,) else "Unexpected SQLite probe result")
    except sqlite3.Error as exc:
        return (False, str(exc))
    except OSError as exc:
        return (False, str(exc))


def create_app() -> FastAPI:
    app = FastAPI(
        title="Pala V2 Local API",
        version="0.1.0-phase0",
        description="Local Phase 0 health foundation for Pala V2. No AWS or cloud dependency.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> JSONResponse:
        db_path = get_db_path()
        db_ok, db_error = check_sqlite(db_path)
        payload = {
            "status": "ok" if db_ok else "degraded",
            "service": "pala-v2-backend",
            "phase": "phase-0",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "database": {
                "engine": "sqlite",
                "ok": db_ok,
                "error": db_error,
            },
            "cloud": "empty",
        }
        return JSONResponse(content=payload, status_code=200 if db_ok else 503)

    return app


app = create_app()
