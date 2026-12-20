"""T05 SQLite-backed in-app alert inbox with mode isolation and duplicate prevention."""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from app.weather.assessment import AssessmentResult, DataMode

AlertFilterMode = Literal["ALL", "LIVE", "REPLAY", "TEST"]

ALERTS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS in_app_alerts (
    alert_id TEXT PRIMARY KEY,
    logical_key TEXT NOT NULL UNIQUE,
    location_id TEXT NOT NULL,
    location_name TEXT NOT NULL,
    assessment_state TEXT NOT NULL,
    night_window_ist TEXT NOT NULL,
    night_window_start_utc TEXT NOT NULL,
    night_window_end_utc TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    data_mode TEXT NOT NULL CHECK (data_mode IN ('LIVE', 'REPLAY', 'TEST')),
    actionable INTEGER NOT NULL DEFAULT 0 CHECK (actionable IN (0, 1)),
    headline TEXT NOT NULL,
    summary TEXT NOT NULL,
    next_step TEXT NOT NULL,
    source_reference TEXT NOT NULL
);
"""

COLD_SIGNAL_STATES = frozenset(
    {
        "COLD_SIGNAL_STRONG_AGREEMENT",
        "COLD_SIGNAL_WITH_DISAGREEMENT",
        "POSSIBLE_COLD_SPLIT_MODELS",
    }
)


@dataclass(frozen=True)
class InAppAlert:
    alert_id: str
    logical_key: str
    location_id: str
    location_name: str
    assessment_state: str
    night_window_ist: str
    night_window_start_utc: str
    night_window_end_utc: str
    created_at_utc: str
    is_read: bool
    data_mode: DataMode
    actionable: bool
    headline: str
    summary: str
    next_step: str
    source_reference: str


@dataclass(frozen=True)
class AlertCreationOutcome:
    created: bool
    deduplicated: bool
    alert: InAppAlert | None
    rejection_reason: str | None


def init_alerts_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.executescript(ALERTS_SCHEMA_SQL)
        conn.commit()


def _row_to_alert(row: tuple) -> InAppAlert:
    return InAppAlert(
        alert_id=row[0],
        logical_key=row[1],
        location_id=row[2],
        location_name=row[3],
        assessment_state=row[4],
        night_window_ist=row[5],
        night_window_start_utc=row[6],
        night_window_end_utc=row[7],
        created_at_utc=row[8],
        is_read=bool(row[9]),
        data_mode=row[10],
        actionable=bool(row[11]),
        headline=row[12],
        summary=row[13],
        next_step=row[14],
        source_reference=row[15],
    )


def _insert_or_get_by_logical_key(
    db_path: Path,
    *,
    logical_key: str,
    location_id: str,
    location_name: str,
    assessment_state: str,
    night_window_ist: str,
    night_window_start_utc: str,
    night_window_end_utc: str,
    data_mode: DataMode,
    actionable: bool,
    headline: str,
    summary: str,
    next_step: str,
    source_reference: str,
    created_at_utc: str | None = None,
) -> AlertCreationOutcome:
    init_alerts_db(db_path)
    created_iso = created_at_utc or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    new_id = str(uuid.uuid4())
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        existing = conn.execute(
            """
            SELECT alert_id, logical_key, location_id, location_name, assessment_state,
                   night_window_ist, night_window_start_utc, night_window_end_utc,
                   created_at_utc, is_read, data_mode, actionable, headline, summary,
                   next_step, source_reference
            FROM in_app_alerts
            WHERE logical_key = ?
            """,
            (logical_key,),
        ).fetchone()
        if existing is not None:
            return AlertCreationOutcome(
                created=False,
                deduplicated=True,
                alert=_row_to_alert(existing),
                rejection_reason=None,
            )

        conn.execute(
            """
            INSERT INTO in_app_alerts (
                alert_id, logical_key, location_id, location_name, assessment_state,
                night_window_ist, night_window_start_utc, night_window_end_utc,
                created_at_utc, is_read, data_mode, actionable, headline, summary,
                next_step, source_reference
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id,
                logical_key,
                location_id,
                location_name,
                assessment_state,
                night_window_ist,
                night_window_start_utc,
                night_window_end_utc,
                created_iso,
                data_mode,
                1 if actionable else 0,
                headline,
                summary,
                next_step,
                source_reference,
            ),
        )
        conn.commit()
        inserted = conn.execute(
            """
            SELECT alert_id, logical_key, location_id, location_name, assessment_state,
                   night_window_ist, night_window_start_utc, night_window_end_utc,
                   created_at_utc, is_read, data_mode, actionable, headline, summary,
                   next_step, source_reference
            FROM in_app_alerts
            WHERE alert_id = ?
            """,
            (new_id,),
        ).fetchone()
    assert inserted is not None
    return AlertCreationOutcome(
        created=True,
        deduplicated=False,
        alert=_row_to_alert(inserted),
        rejection_reason=None,
    )


def record_alert_from_assessment(
    db_path: Path,
    assessment: AssessmentResult,
    *,
    source_reference: str,
    created_at_utc: str | None = None,
) -> AlertCreationOutcome:
    """Evaluate alert eligibility and persist non-duplicate, mode-isolated alert."""
    mode = assessment.data_mode

    # Never emit actionable live alerts from stale/missing/uncertain/unvalidated/no-signal assessments.
    if mode == "LIVE":
        if assessment.state not in COLD_SIGNAL_STATES:
            return AlertCreationOutcome(
                created=False,
                deduplicated=False,
                alert=None,
                rejection_reason=f"LIVE alert ineligible for state={assessment.state}",
            )
        if not assessment.actionable_live_eligible:
            return AlertCreationOutcome(
                created=False,
                deduplicated=False,
                alert=None,
                rejection_reason=(
                    f"LIVE actionable alert blocked: state={assessment.state}, "
                    f"validation_status={assessment.validation_status}"
                ),
            )
        actionable = True
        headline = f"[LIVE] {assessment.headline}"
    elif mode == "REPLAY":
        if assessment.state not in COLD_SIGNAL_STATES:
            return AlertCreationOutcome(
                created=False,
                deduplicated=False,
                alert=None,
                rejection_reason=f"REPLAY cold alert ineligible for state={assessment.state}",
            )
        actionable = False
        headline = f"[HISTORICAL REPLAY — NON-ACTIONABLE] {assessment.headline}"
    else:  # TEST
        actionable = False
        headline = f"[TEST FIXTURE — NON-ACTIONABLE] {assessment.headline}"

    logical_key = f"{mode}:{assessment.station_id}:{assessment.night_date}:{assessment.state}"
    summary = (
        f"{assessment.uncertainty_note} "
        f"(ECMWF 18:00–08:00 IST min: {assessment.ecmwf_full_window_min_c} °C; "
        f"7-model median min: {assessment.ensemble_median_full_window_min_c} °C; "
        f"4-hr sampled min: {assessment.ecmwf_sampled_4hr_min_c} °C)."
    )
    return _insert_or_get_by_logical_key(
        db_path,
        logical_key=logical_key,
        location_id=assessment.station_id,
        location_name=assessment.station_name,
        assessment_state=assessment.state,
        night_window_ist=assessment.night_window_ist,
        night_window_start_utc=assessment.night_window_start_utc,
        night_window_end_utc=assessment.night_window_end_utc,
        data_mode=mode,
        actionable=actionable,
        headline=headline,
        summary=summary,
        next_step=assessment.next_step,
        source_reference=source_reference,
        created_at_utc=created_at_utc,
    )


def create_test_fixture_alert(
    db_path: Path,
    *,
    location_id: str,
    location_name: str,
    night_date: str,
    night_window_ist: str,
    night_window_start_utc: str,
    night_window_end_utc: str,
    created_at_utc: str | None = None,
) -> AlertCreationOutcome:
    """Create an explicitly labelled, non-actionable TEST inbox entry."""
    logical_key = f"TEST:{location_id}:{night_date}:SYNTHETIC_DEMO"
    return _insert_or_get_by_logical_key(
        db_path,
        logical_key=logical_key,
        location_id=location_id,
        location_name=location_name,
        assessment_state="COLD_SIGNAL_WITH_DISAGREEMENT",
        night_window_ist=night_window_ist,
        night_window_start_utc=night_window_start_utc,
        night_window_end_utc=night_window_end_utc,
        data_mode="TEST",
        actionable=False,
        headline="[TEST FIXTURE — NON-ACTIONABLE] Experimental <= 5.0 °C inbox verification entry",
        summary=(
            "Synthetic TEST inbox entry generated strictly to verify SQLite alert persistence, "
            "duplicate prevention, and TEST/REPLAY/LIVE isolation. Not real weather data."
        ),
        next_step="No field action. Verify inbox display and read-state persistence only.",
        source_reference="local-test-fixture",
        created_at_utc=created_at_utc,
    )


def list_alerts(db_path: Path, mode: AlertFilterMode = "ALL") -> list[InAppAlert]:
    init_alerts_db(db_path)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        if mode == "ALL":
            rows = conn.execute(
                """
                SELECT alert_id, logical_key, location_id, location_name, assessment_state,
                       night_window_ist, night_window_start_utc, night_window_end_utc,
                       created_at_utc, is_read, data_mode, actionable, headline, summary,
                       next_step, source_reference
                FROM in_app_alerts
                ORDER BY created_at_utc DESC, alert_id DESC
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT alert_id, logical_key, location_id, location_name, assessment_state,
                       night_window_ist, night_window_start_utc, night_window_end_utc,
                       created_at_utc, is_read, data_mode, actionable, headline, summary,
                       next_step, source_reference
                FROM in_app_alerts
                WHERE data_mode = ?
                ORDER BY created_at_utc DESC, alert_id DESC
                """,
                (mode,),
            ).fetchall()
    return [_row_to_alert(r) for r in rows]


def mark_alert_read(db_path: Path, alert_id: str, is_read: bool = True) -> InAppAlert | None:
    init_alerts_db(db_path)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.execute(
            "UPDATE in_app_alerts SET is_read = ? WHERE alert_id = ?",
            (1 if is_read else 0, alert_id),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT alert_id, logical_key, location_id, location_name, assessment_state,
                   night_window_ist, night_window_start_utc, night_window_end_utc,
                   created_at_utc, is_read, data_mode, actionable, headline, summary,
                   next_step, source_reference
            FROM in_app_alerts
            WHERE alert_id = ?
            """,
            (alert_id,),
        ).fetchone()
    return _row_to_alert(row) if row is not None else None
