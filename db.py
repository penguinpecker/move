"""Thread-safe SQLite store for Move watch sessions, sets, and wrist biomarker telemetry."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkoutDB:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    device_model TEXT NOT NULL DEFAULT 'Wear OS Watch',
                    body_weight_kg REAL NOT NULL DEFAULT 72.0,
                    age INTEGER NOT NULL DEFAULT 26,
                    language_code TEXT NOT NULL DEFAULT 'en-IN',
                    total_reps INTEGER NOT NULL DEFAULT 0,
                    total_sets INTEGER NOT NULL DEFAULT 0,
                    total_calories REAL NOT NULL DEFAULT 0.0,
                    total_volume_kg REAL NOT NULL DEFAULT 0.0,
                    peak_hr_bpm REAL NOT NULL DEFAULT 0.0,
                    avg_hrv_ms REAL NOT NULL DEFAULT 58.0,
                    ai_summary_json TEXT
                );

                CREATE TABLE IF NOT EXISTS workout_sets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    set_number INTEGER NOT NULL,
                    workout_key TEXT NOT NULL,
                    workout_name TEXT NOT NULL,
                    muscle_group TEXT NOT NULL,
                    sensor_source TEXT NOT NULL DEFAULT 'watch_imu',
                    reps INTEGER NOT NULL,
                    load_kg REAL NOT NULL DEFAULT 0.0,
                    duration_sec REAL NOT NULL DEFAULT 0.0,
                    calories_kcal REAL NOT NULL DEFAULT 0.0,
                    avg_hr_bpm REAL NOT NULL DEFAULT 128.0,
                    peak_hr_bpm REAL NOT NULL DEFAULT 138.0,
                    hr_zone INTEGER NOT NULL DEFAULT 3,
                    hrv_rmssd_ms REAL NOT NULL DEFAULT 50.0,
                    velocity_loss_pct REAL NOT NULL DEFAULT 0.0,
                    gyro_stability_score REAL NOT NULL DEFAULT 92.0,
                    prism_fatigue_state TEXT,
                    prism_breakdown_risk REAL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_session(
        self,
        body_weight_kg: float = 72.0,
        age: int = 26,
        language_code: str = "en-IN",
        device_model: str = "Samsung Galaxy Watch (Wear OS)",
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sessions (started_at, device_model, body_weight_kg, age, language_code)
                VALUES (?, ?, ?, ?, ?)
                """,
                (now, device_model, float(body_weight_kg), int(age), language_code),
            )
            sid = cur.lastrowid
        return self.get_session(sid)

    def log_set(
        self,
        session_id: int,
        workout_key: str,
        workout_name: str,
        muscle_group: str,
        reps: int,
        load_kg: float,
        duration_sec: float,
        calories_kcal: float,
        avg_hr_bpm: float,
        peak_hr_bpm: float,
        hr_zone: int,
        hrv_rmssd_ms: float,
        velocity_loss_pct: float,
        gyro_stability_score: float,
        sensor_source: str = "watch_imu",
        prism_fatigue_state: Optional[str] = None,
        prism_breakdown_risk: Optional[float] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id, peak_hr_bpm FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                raise KeyError(f"Session {session_id} not found")

            count_row = conn.execute(
                "SELECT COUNT(*) AS c FROM workout_sets WHERE session_id = ? AND workout_key = ?",
                (session_id, workout_key),
            ).fetchone()
            set_number = int(count_row["c"]) + 1

            cur = conn.execute(
                """
                INSERT INTO workout_sets (
                    session_id, set_number, workout_key, workout_name, muscle_group,
                    sensor_source, reps, load_kg, duration_sec, calories_kcal,
                    avg_hr_bpm, peak_hr_bpm, hr_zone, hrv_rmssd_ms,
                    velocity_loss_pct, gyro_stability_score,
                    prism_fatigue_state, prism_breakdown_risk, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    set_number,
                    workout_key,
                    workout_name,
                    muscle_group,
                    sensor_source,
                    int(reps),
                    float(load_kg),
                    float(duration_sec),
                    float(calories_kcal),
                    float(avg_hr_bpm),
                    float(peak_hr_bpm),
                    int(hr_zone),
                    float(hrv_rmssd_ms),
                    float(velocity_loss_pct),
                    float(gyro_stability_score),
                    prism_fatigue_state,
                    prism_breakdown_risk,
                    now,
                ),
            )
            set_id = cur.lastrowid

            new_peak = max(float(row["peak_hr_bpm"] or 0.0), float(peak_hr_bpm))
            conn.execute(
                """
                UPDATE sessions
                SET total_reps = total_reps + ?,
                    total_sets = total_sets + 1,
                    total_calories = ROUND(total_calories + ?, 2),
                    total_volume_kg = ROUND(total_volume_kg + ?, 1),
                    peak_hr_bpm = ?,
                    avg_hrv_ms = ROUND(?, 1)
                WHERE id = ?
                """,
                (
                    int(reps),
                    float(calories_kcal),
                    round(int(reps) * float(load_kg), 1),
                    new_peak,
                    float(hrv_rmssd_ms),
                    session_id,
                ),
            )
            created = conn.execute("SELECT * FROM workout_sets WHERE id = ?", (set_id,)).fetchone()
            return dict(created)

    def save_summary(self, session_id: int, summary: Dict[str, Any]) -> None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET ended_at = ?, ai_summary_json = ? WHERE id = ?",
                (now, json.dumps(summary), session_id),
            )

    def get_session(self, session_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return None
            sets = conn.execute(
                "SELECT * FROM workout_sets WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            data = dict(row)
            data["ai_summary"] = json.loads(data["ai_summary_json"]) if data.get("ai_summary_json") else None
            data.pop("ai_summary_json", None)
            data["sets"] = [dict(s) for s in sets]
            return data

    def list_sessions(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["ai_summary"] = json.loads(d["ai_summary_json"]) if d.get("ai_summary_json") else None
                d.pop("ai_summary_json", None)
                out.append(d)
            return out
