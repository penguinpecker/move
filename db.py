"""Thread-safe SQLite store for Kinesis AI workout sessions, sets, and AI telemetry."""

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
                    body_weight_kg REAL NOT NULL DEFAULT 72.0,
                    language_code TEXT NOT NULL DEFAULT 'en-IN',
                    total_reps INTEGER NOT NULL DEFAULT 0,
                    total_sets INTEGER NOT NULL DEFAULT 0,
                    total_calories REAL NOT NULL DEFAULT 0.0,
                    total_volume_kg REAL NOT NULL DEFAULT 0.0,
                    ai_summary_json TEXT
                );

                CREATE TABLE IF NOT EXISTS workout_sets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    set_number INTEGER NOT NULL,
                    exercise_key TEXT NOT NULL,
                    exercise_name TEXT NOT NULL,
                    muscle_group TEXT NOT NULL,
                    detection_source TEXT NOT NULL DEFAULT 'pose_auto',
                    reps INTEGER NOT NULL,
                    load_kg REAL NOT NULL DEFAULT 0.0,
                    duration_sec REAL NOT NULL DEFAULT 0.0,
                    calories_kcal REAL NOT NULL DEFAULT 0.0,
                    effective_met REAL NOT NULL DEFAULT 5.0,
                    avg_rom_pct REAL NOT NULL DEFAULT 100.0,
                    avg_tempo_sec REAL NOT NULL DEFAULT 2.0,
                    prism_fatigue_state TEXT,
                    prism_breakdown_risk REAL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_session(self, body_weight_kg: float = 72.0, language_code: str = "en-IN") -> Dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sessions (started_at, body_weight_kg, language_code)
                VALUES (?, ?, ?)
                """,
                (now, float(body_weight_kg), language_code),
            )
            sid = cur.lastrowid
        return self.get_session(sid)

    def log_set(
        self,
        session_id: int,
        exercise_key: str,
        exercise_name: str,
        muscle_group: str,
        reps: int,
        load_kg: float,
        duration_sec: float,
        calories_kcal: float,
        effective_met: float,
        detection_source: str = "pose_auto",
        avg_rom_pct: float = 100.0,
        avg_tempo_sec: float = 2.0,
        prism_fatigue_state: Optional[str] = None,
        prism_breakdown_risk: Optional[float] = None,
    ) -> Dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                raise KeyError(f"Session {session_id} not found")

            count_row = conn.execute(
                "SELECT COUNT(*) AS c FROM workout_sets WHERE session_id = ? AND exercise_key = ?",
                (session_id, exercise_key),
            ).fetchone()
            set_number = int(count_row["c"]) + 1

            cur = conn.execute(
                """
                INSERT INTO workout_sets (
                    session_id, set_number, exercise_key, exercise_name, muscle_group,
                    detection_source, reps, load_kg, duration_sec, calories_kcal,
                    effective_met, avg_rom_pct, avg_tempo_sec,
                    prism_fatigue_state, prism_breakdown_risk, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    set_number,
                    exercise_key,
                    exercise_name,
                    muscle_group,
                    detection_source,
                    int(reps),
                    float(load_kg),
                    float(duration_sec),
                    float(calories_kcal),
                    float(effective_met),
                    float(avg_rom_pct),
                    float(avg_tempo_sec),
                    prism_fatigue_state,
                    prism_breakdown_risk,
                    now,
                ),
            )
            set_id = cur.lastrowid

            conn.execute(
                """
                UPDATE sessions
                SET total_reps = total_reps + ?,
                    total_sets = total_sets + 1,
                    total_calories = ROUND(total_calories + ?, 2),
                    total_volume_kg = ROUND(total_volume_kg + ?, 1)
                WHERE id = ?
                """,
                (int(reps), float(calories_kcal), round(int(reps) * float(load_kg), 1), session_id),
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
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["ai_summary"] = json.loads(d["ai_summary_json"]) if d.get("ai_summary_json") else None
                d.pop("ai_summary_json", None)
                out.append(d)
            return out
