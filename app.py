"""Move — Pure Wrist Sensor & Biomarker FastAPI Backend (Wear OS / Galaxy Watch + Sarvam AI)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from calories import calculate_biomarker_calories, compute_hr_zone, list_catalog
from db import WorkoutDB
from sarvam_services import SarvamWatchServices, load_dotenv

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "move.db"

load_dotenv(BASE_DIR / ".env")
API_KEY = os.environ.get("SARVAM_API_KEY", "").strip()
if not API_KEY:
    raise RuntimeError("Missing SARVAM_API_KEY in .env or environment")

db = WorkoutDB(DB_PATH)
sarvam = SarvamWatchServices(API_KEY)

app = FastAPI(
    title="Move — Wrist Sensor & Biomarker Engine (Sarvam AI)",
    description="Zero-camera smartwatch IMU + Heart Rate/HRV auto-workout tracker powered by Sarvam AI.",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SessionCreate(BaseModel):
    body_weight_kg: float = Field(default=72.0, ge=35.0, le=200.0)
    age: int = Field(default=26, ge=14, le=85)
    language_code: str = Field(default="en-IN")
    device_model: str = Field(default="Samsung Galaxy Watch (Wear OS)")


class SensorSetLogRequest(BaseModel):
    workout: str
    reps: int = Field(..., ge=1, le=500)
    duration_sec: float = Field(..., ge=0.5, le=7200.0)
    avg_hr_bpm: float = Field(default=132.0, ge=50.0, le=220.0)
    peak_hr_bpm: float = Field(default=144.0, ge=50.0, le=220.0)
    hrv_rmssd_ms: float = Field(default=48.0, ge=5.0, le=180.0)
    velocity_loss_pct: float = Field(default=12.0, ge=0.0, le=100.0)
    gyro_stability_score: float = Field(default=90.0, ge=0.0, le=100.0)
    body_weight_kg: float = Field(default=72.0, ge=35.0, le=200.0)
    age: int = Field(default=26, ge=14, le=85)
    load_kg: float = Field(default=0.0, ge=0.0, le=400.0)
    sensor_source: str = Field(default="watch_imu")
    prism_fatigue_state: Optional[str] = None
    prism_breakdown_risk: Optional[float] = None


class PrismBiomarkerRequest(BaseModel):
    workout: str
    set_number: int = 1
    reps_completed: int = 0
    hr_bpm: float = 135.0
    hr_zone: int = 3
    hrv_rmssd_ms: float = 48.0
    velocity_loss_pct: float = 12.0
    gyro_stability_score: float = 92.0
    load_kg: float = 0.0
    rest_before_set_sec: float = 60.0
    total_session_calories: float = 0.0
    total_session_reps: int = 0


class SpeakRequest(BaseModel):
    text: str
    language_code: str = Field(default="en-IN")
    pace: float = Field(default=1.08, ge=0.7, le=1.4)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": "Move",
        "mode": "wrist_sensors_and_biomarkers",
        "camera_used": False,
        "sarvam_products": [
            "sarvam-prism (Biomarker & VBT Fatigue Radar)",
            "bulbul:v3 (Multilingual Earbud Coach)",
            "saaras:v4 (Tap-to-Speak Wrist Voice Commands)",
            "sarvam-105b (Sports-Science Recovery & Intent Router)",
        ],
    }


@app.get("/api/workouts")
def get_workouts():
    return {"workouts": list_catalog()}


@app.post("/api/sessions", status_code=201)
def create_session(payload: SessionCreate):
    return db.create_session(
        body_weight_kg=payload.body_weight_kg,
        age=payload.age,
        language_code=payload.language_code,
        device_model=payload.device_model,
    )


@app.get("/api/sessions")
def list_sessions():
    return {"sessions": db.list_sessions(limit=20)}


@app.get("/api/sessions/{session_id}")
def get_session(session_id: int):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@app.post("/api/sessions/{session_id}/sets", status_code=201)
def log_set(session_id: int, payload: SensorSetLogRequest):
    calc = calculate_biomarker_calories(
        workout=payload.workout,
        reps=payload.reps,
        duration_sec=payload.duration_sec,
        avg_hr_bpm=payload.avg_hr_bpm,
        body_weight_kg=payload.body_weight_kg,
        age=payload.age,
        load_kg=payload.load_kg,
    )
    try:
        logged = db.log_set(
            session_id=session_id,
            workout_key=calc["workout_key"],
            workout_name=calc["workout_name"],
            muscle_group=calc["muscle_group"],
            reps=payload.reps,
            load_kg=payload.load_kg,
            duration_sec=payload.duration_sec,
            calories_kcal=calc["calories_kcal"],
            avg_hr_bpm=payload.avg_hr_bpm,
            peak_hr_bpm=payload.peak_hr_bpm,
            hr_zone=calc["hr_zone"],
            hrv_rmssd_ms=payload.hrv_rmssd_ms,
            velocity_loss_pct=payload.velocity_loss_pct,
            gyro_stability_score=payload.gyro_stability_score,
            sensor_source=payload.sensor_source,
            prism_fatigue_state=payload.prism_fatigue_state,
            prism_breakdown_risk=payload.prism_breakdown_risk,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"set": logged, "biomarkers": calc, "session": db.get_session(session_id)}


@app.post("/api/sarvam/fatigue-prism")
def fatigue_prism(payload: PrismBiomarkerRequest):
    try:
        data = payload.model_dump()
        data["hr_zone_info"] = compute_hr_zone(payload.hr_bpm)
        return sarvam.prism_biomarker_check(data)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam Prism error: {exc}")


@app.post("/api/sarvam/speak")
def speak(payload: SpeakRequest):
    try:
        return sarvam.speak_cue(
            text=payload.text,
            language_code=payload.language_code,
            pace=payload.pace,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam TTS error: {exc}")


@app.post("/api/sarvam/voice-command")
async def voice_command(
    audio: UploadFile = File(...),
    language_code: str = Form(default="unknown"),
    context_json: str = Form(default="{}"),
):
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    try:
        ctx = json.loads(context_json) if context_json else {}
    except Exception:
        ctx = {}
    try:
        return sarvam.process_voice_command(
            audio_bytes=audio_bytes,
            filename=audio.filename or "watch_cmd.m4a",
            language_code=language_code,
            current_context=ctx,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam STT error: {exc}")


@app.post("/api/sessions/{session_id}/summary")
def workout_summary(session_id: int):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        summary = sarvam.generate_biomarker_summary(session)
        db.save_summary(session_id, summary)
        return {"summary": summary, "session": db.get_session(session_id)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam 105B summary error: {exc}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
