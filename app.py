"""Kinesis AI — FastAPI server powering real-time auto-workout detection + 5 Sarvam AI products."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from calories import calculate_calories, list_catalog
from db import WorkoutDB
from sarvam_services import SarvamGymServices, load_dotenv

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "kinesis.db"

load_dotenv(BASE_DIR / ".env")
API_KEY = os.environ.get("SARVAM_API_KEY", "").strip()
if not API_KEY:
    raise RuntimeError("Missing SARVAM_API_KEY in .env or environment")

db = WorkoutDB(DB_PATH)
sarvam = SarvamGymServices(API_KEY)

app = FastAPI(
    title="Kinesis AI — Sarvam Year-End Hackathon",
    description="Autonomous kinetic telemetry: auto-detecting workout, sets, reps & calorie engine powered by 5 Sarvam AI products.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------- Pydantic Schemas ---------------- #

class SessionCreate(BaseModel):
    body_weight_kg: float = Field(default=72.0, ge=35.0, le=200.0)
    language_code: str = Field(default="en-IN")


class SetLogRequest(BaseModel):
    exercise: str
    reps: int = Field(..., ge=1, le=500)
    duration_sec: float = Field(..., ge=0.5, le=7200.0)
    body_weight_kg: float = Field(default=72.0, ge=35.0, le=200.0)
    load_kg: float = Field(default=0.0, ge=0.0, le=400.0)
    custom_met: Optional[float] = None
    detection_source: str = Field(default="pose_auto")
    avg_rom_pct: float = Field(default=92.0, ge=0.0, le=100.0)
    avg_tempo_sec: float = Field(default=2.0, ge=0.2, le=30.0)
    prism_fatigue_state: Optional[str] = None
    prism_breakdown_risk: Optional[float] = None


class CalorieEstimateRequest(BaseModel):
    exercise: str
    reps: int = Field(default=0, ge=0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    body_weight_kg: float = Field(default=72.0, ge=35.0, le=200.0)
    load_kg: float = Field(default=0.0, ge=0.0, le=400.0)
    custom_met: Optional[float] = None


class VisionRequest(BaseModel):
    image_data_uri: str
    pose_hint: Optional[str] = None
    language_code: str = Field(default="en-IN")


class PrismRequest(BaseModel):
    exercise: str
    set_number: int = 1
    reps_completed: int = 0
    avg_rom_pct: float = 95.0
    rom_drop_pct: float = 0.0
    avg_tempo_sec: float = 2.0
    tempo_slowdown_ratio: float = 1.0
    load_kg: float = 0.0
    rest_before_set_sec: float = 60.0
    total_session_calories: float = 0.0
    total_session_reps: int = 0


class SpeakRequest(BaseModel):
    text: str
    language_code: str = Field(default="en-IN")
    pace: float = Field(default=1.05, ge=0.7, le=1.4)


# ---------------- Routes ---------------- #

@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": "Kinesis AI",
        "sarvam_products": [
            "glm5.3-flash (Vision Exercise & Form)",
            "sarvam-prism (System-1 Fatigue & Form Risk)",
            "bulbul:v3 (Multilingual Voice Spotter)",
            "saaras:v4 (Hands-Free Gym Voice Commands)",
            "sarvam-105b (Coach & Progressive Overload)",
        ],
    }


@app.get("/api/exercises")
def get_exercises():
    return {"exercises": list_catalog()}


@app.post("/api/sessions", status_code=201)
def create_session(payload: SessionCreate):
    return db.create_session(
        body_weight_kg=payload.body_weight_kg,
        language_code=payload.language_code,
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


@app.post("/api/calories/estimate")
def estimate_calories(payload: CalorieEstimateRequest):
    return calculate_calories(
        exercise=payload.exercise,
        reps=payload.reps,
        duration_sec=payload.duration_sec,
        body_weight_kg=payload.body_weight_kg,
        load_kg=payload.load_kg,
        custom_met=payload.custom_met,
    )


@app.post("/api/sessions/{session_id}/sets", status_code=201)
def log_set(session_id: int, payload: SetLogRequest):
    calc = calculate_calories(
        exercise=payload.exercise,
        reps=payload.reps,
        duration_sec=payload.duration_sec,
        body_weight_kg=payload.body_weight_kg,
        load_kg=payload.load_kg,
        custom_met=payload.custom_met,
    )
    try:
        logged = db.log_set(
            session_id=session_id,
            exercise_key=calc["exercise_key"],
            exercise_name=calc["exercise_name"],
            muscle_group=calc["muscle_group"],
            reps=payload.reps,
            load_kg=payload.load_kg,
            duration_sec=payload.duration_sec,
            calories_kcal=calc["calories_kcal"],
            effective_met=calc["effective_met"],
            detection_source=payload.detection_source,
            avg_rom_pct=payload.avg_rom_pct,
            avg_tempo_sec=payload.avg_tempo_sec,
            prism_fatigue_state=payload.prism_fatigue_state,
            prism_breakdown_risk=payload.prism_breakdown_risk,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Session not found")
    session = db.get_session(session_id)
    return {"set": logged, "session": session}


@app.post("/api/sarvam/vision-detect")
def vision_detect(payload: VisionRequest):
    try:
        return sarvam.vision_analyze_frame(
            image_data_uri=payload.image_data_uri,
            pose_hint=payload.pose_hint,
            language_code=payload.language_code,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam vision error: {exc}")


@app.post("/api/sarvam/fatigue-prism")
def fatigue_prism(payload: PrismRequest):
    try:
        return sarvam.prism_fatigue_assessment(payload.model_dump())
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
    import json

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
            filename=audio.filename or "command.webm",
            language_code=language_code,
            current_context=ctx,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam STT/Intent error: {exc}")


@app.post("/api/sessions/{session_id}/summary")
def workout_summary(session_id: int):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        summary = sarvam.generate_workout_summary(session)
        db.save_summary(session_id, summary)
        return {"summary": summary, "session": db.get_session(session_id)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam 105B summary error: {exc}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
