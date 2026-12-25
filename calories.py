"""Clinical Biomarker & Wrist IMU Calorie Engine (Keytel Heart-Rate + Mechanical Load).

Zero camera dependency — powered purely by wearable PPG Heart Rate, HRV,
and 3-axis Accelerometer + Gyroscope kinematics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class WorkoutSensorProfile:
    key: str
    name: str
    muscle_group: str
    met: float
    kcal_per_rep_base: float
    dominant_sensor_signature: str
    target_hr_zone: str


WORKOUTS: Dict[str, WorkoutSensorProfile] = {
    "bicep_curls": WorkoutSensorProfile(
        key="bicep_curls",
        name="Bicep Curls",
        muscle_group="Biceps & Forearms",
        met=4.2,
        kcal_per_rep_base=0.19,
        dominant_sensor_signature="High forearm pitch gyro (3.2+ rad/s) + vertical Y arc",
        target_hr_zone="Zone 2-3",
    ),
    "overhead_press": WorkoutSensorProfile(
        key="overhead_press",
        name="Overhead Press",
        muscle_group="Shoulders & Triceps",
        met=5.2,
        kcal_per_rep_base=0.28,
        dominant_sensor_signature="High vertical linear Y-accel drive + low wrist pitch",
        target_hr_zone="Zone 3",
    ),
    "bench_pushup": WorkoutSensorProfile(
        key="bench_pushup",
        name="Bench / Push-ups",
        muscle_group="Chest & Triceps",
        met=6.8,
        kcal_per_rep_base=0.35,
        dominant_sensor_signature="Horizontal chest-normal X/Z thrust + braced wrist",
        target_hr_zone="Zone 3-4",
    ),
    "squats": WorkoutSensorProfile(
        key="squats",
        name="Squats",
        muscle_group="Quads & Glutes",
        met=6.0,
        kcal_per_rep_base=0.40,
        dominant_sensor_signature="Low-frequency symmetric whole-body vertical G-wave (0.4-0.6 Hz)",
        target_hr_zone="Zone 3-4",
    ),
    "lateral_raises": WorkoutSensorProfile(
        key="lateral_raises",
        name="Lateral Raises",
        muscle_group="Lateral Delts",
        met=4.4,
        kcal_per_rep_base=0.20,
        dominant_sensor_signature="High abduction roll gyro + lateral X-axis sweep",
        target_hr_zone="Zone 2-3",
    ),
    "hiit_cardio": WorkoutSensorProfile(
        key="hiit_cardio",
        name="HIIT / Sprint",
        muscle_group="Cardiovascular & Full Body",
        met=10.5,
        kcal_per_rep_base=0.32,
        dominant_sensor_signature="High-cadence (>1.8 Hz) impact spikes (>18 m/s2)",
        target_hr_zone="Zone 4-5",
    ),
}


def normalize_workout_key(raw: str) -> str:
    cleaned = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "curl": "bicep_curls",
        "curls": "bicep_curls",
        "bicep_curl": "bicep_curls",
        "shoulder_press": "overhead_press",
        "press": "overhead_press",
        "pushups": "bench_pushup",
        "push_ups": "bench_pushup",
        "bench_press": "bench_pushup",
        "bench": "bench_pushup",
        "squat": "squats",
        "lateral_raise": "lateral_raises",
        "hiit": "hiit_cardio",
        "running": "hiit_cardio",
        "cardio": "hiit_cardio",
    }
    return aliases.get(cleaned, cleaned)


def get_workout_profile(workout: str) -> WorkoutSensorProfile:
    key = normalize_workout_key(workout)
    if key in WORKOUTS:
        return WORKOUTS[key]
    return WorkoutSensorProfile(
        key=key or "strength",
        name=(workout or "Strength").strip().title(),
        muscle_group="Full Body",
        met=5.5,
        kcal_per_rep_base=0.28,
        dominant_sensor_signature="Multi-axis wrist IMU cadence",
        target_hr_zone="Zone 3",
    )


def compute_hr_zone(hr_bpm: float, age: int = 26) -> dict:
    max_hr = max(140.0, 208.0 - 0.7 * float(age))  # Tanaka clinical max HR
    pct = (float(hr_bpm) / max_hr) * 100.0
    if pct < 60:
        zone, label = 1, "Zone 1 · Recovery"
    elif pct < 70:
        zone, label = 2, "Zone 2 · Fat Burn"
    elif pct < 80:
        zone, label = 3, "Zone 3 · Aerobic"
    elif pct < 90:
        zone, label = 4, "Zone 4 · Threshold"
    else:
        zone, label = 5, "Zone 5 · Redline"
    return {"zone": zone, "label": label, "max_hr_pct": round(pct, 1), "max_hr": round(max_hr)}


def calculate_biomarker_calories(
    workout: str,
    reps: int,
    duration_sec: float,
    avg_hr_bpm: float = 132.0,
    body_weight_kg: float = 72.0,
    age: int = 26,
    sex: str = "male",
    load_kg: float = 0.0,
) -> dict:
    """
    Clinical Heart-Rate Energy Expenditure (Keytel et al., 2005, J Sports Sci):
      Male:   kcal/min = (-55.0969 + 0.6309*HR + 0.1988*W + 0.2017*Age) / 4.184
      Female: kcal/min = (-20.4022 + 0.4472*HR - 0.1263*W + 0.074*Age) / 4.184
    Blended with anaerobic mechanical work for short heavy resistance sets
    (where HR lags true ATP-PCr expenditure).
    """
    profile = get_workout_profile(workout)
    weight = max(35.0, min(200.0, float(body_weight_kg)))
    hr = max(55.0, min(215.0, float(avg_hr_bpm)))
    age_val = max(14, min(85, int(age)))
    secs = max(0.0, float(duration_sec))
    load = max(0.0, min(400.0, float(load_kg)))
    rep_count = max(0, int(reps))

    if (sex or "male").lower().startswith("f"):
        kcal_per_min = (-20.4022 + 0.4472 * hr - 0.1263 * weight + 0.074 * age_val) / 4.184
    else:
        kcal_per_min = (-55.0969 + 0.6309 * hr + 0.1988 * weight + 0.2017 * age_val) / 4.184

    kcal_per_min = max(1.5, kcal_per_min)
    kcal_hr = kcal_per_min * (secs / 60.0)

    # Anaerobic mechanical work adjustment for resistance reps + load
    load_factor = 1.0 + (load / 35.0) * 0.42
    kcal_mechanical = rep_count * profile.kcal_per_rep_base * (weight / 70.0) * load_factor

    # Combine HR aerobic burn with mechanical resistance work cleanly
    kcal_total = max(kcal_hr, 0.65 * kcal_hr + 0.55 * kcal_mechanical)
    zone_info = compute_hr_zone(hr, age=age_val)

    return {
        "workout_key": profile.key,
        "workout_name": profile.name,
        "muscle_group": profile.muscle_group,
        "calories_kcal": round(kcal_total, 2),
        "kcal_per_min": round(kcal_per_min, 2),
        "hr_zone": zone_info["zone"],
        "hr_zone_label": zone_info["label"],
        "max_hr_pct": zone_info["max_hr_pct"],
        "volume_kg": round(rep_count * load, 1),
    }


def list_catalog() -> list[dict]:
    return [
        {
            "key": w.key,
            "name": w.name,
            "muscle_group": w.muscle_group,
            "met": w.met,
            "sensor_signature": w.dominant_sensor_signature,
            "target_hr_zone": w.target_hr_zone,
        }
        for w in WORKOUTS.values()
    ]
