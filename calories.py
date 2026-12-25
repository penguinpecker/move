"""Deterministic exercise catalog & calorie burn engine (MET + mechanical work)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class ExerciseProfile:
    key: str
    name: str
    muscle_group: str
    met: float
    kcal_per_rep_base: float  # at 70 kg bodyweight, bodyweight/light load
    auto_pose_supported: bool
    primary_joints: str
    cue_down: str
    cue_up: str


EXERCISES: Dict[str, ExerciseProfile] = {
    "squats": ExerciseProfile(
        key="squats",
        name="Squats",
        muscle_group="Quads & Glutes",
        met=5.5,
        kcal_per_rep_base=0.36,
        auto_pose_supported=True,
        primary_joints="Hip & Knee",
        cue_down="Sit back, thighs parallel",
        cue_up="Drive through heels",
    ),
    "pushups": ExerciseProfile(
        key="pushups",
        name="Push-ups",
        muscle_group="Chest & Triceps",
        met=8.0,
        kcal_per_rep_base=0.34,
        auto_pose_supported=True,
        primary_joints="Elbow & Shoulder",
        cue_down="Chest close to floor, core braced",
        cue_up="Press smoothly to lockout",
    ),
    "bicep_curls": ExerciseProfile(
        key="bicep_curls",
        name="Bicep Curls",
        muscle_group="Biceps",
        met=4.0,
        kcal_per_rep_base=0.18,
        auto_pose_supported=True,
        primary_joints="Elbow",
        cue_down="Control eccentric, elbows pinned",
        cue_up="Squeeze biceps at peak",
    ),
    "shoulder_press": ExerciseProfile(
        key="shoulder_press",
        name="Overhead Press",
        muscle_group="Shoulders & Triceps",
        met=5.0,
        kcal_per_rep_base=0.26,
        auto_pose_supported=True,
        primary_joints="Shoulder & Elbow",
        cue_down="Lower under control to ear level",
        cue_up="Press vertically, ribs stacked",
    ),
    "jumping_jacks": ExerciseProfile(
        key="jumping_jacks",
        name="Jumping Jacks",
        muscle_group="Full Body Cardio",
        met=8.2,
        kcal_per_rep_base=0.22,
        auto_pose_supported=True,
        primary_joints="Shoulders & Ankles",
        cue_down="Land softly on balls of feet",
        cue_up="Full overhead arm sweep",
    ),
    "lunges": ExerciseProfile(
        key="lunges",
        name="Lunges",
        muscle_group="Quads, Glutes & Hamstrings",
        met=6.0,
        kcal_per_rep_base=0.38,
        auto_pose_supported=True,
        primary_joints="Front & Rear Knee",
        cue_down="Drop back knee straight down",
        cue_up="Push up through front mid-foot",
    ),
    "deadlifts": ExerciseProfile(
        key="deadlifts",
        name="Deadlifts",
        muscle_group="Posterior Chain",
        met=6.5,
        kcal_per_rep_base=0.48,
        auto_pose_supported=False,
        primary_joints="Hip Hinge",
        cue_down="Hinge hips, bar close to shins",
        cue_up="Lock hips with neutral spine",
    ),
    "bench_press": ExerciseProfile(
        key="bench_press",
        name="Bench Press",
        muscle_group="Chest & Triceps",
        met=6.0,
        kcal_per_rep_base=0.40,
        auto_pose_supported=False,
        primary_joints="Shoulder & Elbow",
        cue_down="Scapulae retracted, touch mid-chest",
        cue_up="Drive bar cleanly to lockout",
    ),
    "pullups": ExerciseProfile(
        key="pullups",
        name="Pull-ups",
        muscle_group="Lats & Biceps",
        met=8.0,
        kcal_per_rep_base=0.55,
        auto_pose_supported=False,
        primary_joints="Shoulder & Elbow",
        cue_down="Full dead-hang stretch",
        cue_up="Pull chest toward bar",
    ),
    "burpees": ExerciseProfile(
        key="burpees",
        name="Burpees",
        muscle_group="Full Body HIIT",
        met=10.5,
        kcal_per_rep_base=0.65,
        auto_pose_supported=False,
        primary_joints="Full Body",
        cue_down="Tight plank transition",
        cue_up="Explosive vertical jump",
    ),
    "kettlebell_swings": ExerciseProfile(
        key="kettlebell_swings",
        name="Kettlebell Swings",
        muscle_group="Glutes, Hamstrings & Core",
        met=9.8,
        kcal_per_rep_base=0.45,
        auto_pose_supported=False,
        primary_joints="Hip Hinge",
        cue_down="Hike bell high between hips",
        cue_up="Snap glutes to float bell",
    ),
    "plank": ExerciseProfile(
        key="plank",
        name="Plank",
        muscle_group="Core",
        met=4.2,
        kcal_per_rep_base=0.0,
        auto_pose_supported=False,
        primary_joints="Core Isometric",
        cue_down="Keep glutes and ribs braced",
        cue_up="Neutral neck, steady breathing",
    ),
}


def normalize_exercise_key(raw: str) -> str:
    cleaned = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "squat": "squats",
        "bodyweight_squat": "squats",
        "goblet_squat": "squats",
        "barbell_squat": "squats",
        "push_up": "pushups",
        "push_ups": "pushups",
        "pushup": "pushups",
        "curl": "bicep_curls",
        "curls": "bicep_curls",
        "bicep_curl": "bicep_curls",
        "dumbbell_curl": "bicep_curls",
        "dumbbell_bicep_curl": "bicep_curls",
        "overhead_press": "shoulder_press",
        "military_press": "shoulder_press",
        "dumbbell_shoulder_press": "shoulder_press",
        "jumping_jack": "jumping_jacks",
        "star_jumps": "jumping_jacks",
        "lunge": "lunges",
        "reverse_lunge": "lunges",
        "walking_lunge": "lunges",
        "deadlift": "deadlifts",
        "romanian_deadlift": "deadlifts",
        "pull_up": "pullups",
        "pull_ups": "pullups",
        "chin_up": "pullups",
        "burpee": "burpees",
        "kettlebell_swing": "kettlebell_swings",
    }
    return aliases.get(cleaned, cleaned)


def get_exercise_profile(exercise: str, custom_met: Optional[float] = None) -> ExerciseProfile:
    key = normalize_exercise_key(exercise)
    if key in EXERCISES:
        return EXERCISES[key]
    display = exercise.strip().title() if exercise and exercise.strip() else "General Strength"
    return ExerciseProfile(
        key=key or "general_strength",
        name=display,
        muscle_group="Full Body",
        met=float(custom_met) if custom_met and custom_met > 1.0 else 5.0,
        kcal_per_rep_base=0.28,
        auto_pose_supported=False,
        primary_joints="Multi-Joint",
        cue_down="Maintain controlled eccentric tempo",
        cue_up="Drive cleanly with braced core",
    )


def calculate_calories(
    exercise: str,
    reps: int,
    duration_sec: float,
    body_weight_kg: float = 72.0,
    load_kg: float = 0.0,
    custom_met: Optional[float] = None,
) -> dict:
    """
    Deterministic calorie burn combining:
    1. Compendium MET formula: kcal_met = MET * 3.5 * weight_kg / 200 * (duration_sec / 60)
    2. Mechanical rep + external load work bonus (prevents undercounting short heavy sets).
    We blend 60% MET active-duration burn + 40% rep-work burn (or 100% MET for isometrics).
    """
    profile = get_exercise_profile(exercise, custom_met=custom_met)
    weight = max(35.0, min(200.0, float(body_weight_kg)))
    load = max(0.0, min(400.0, float(load_kg)))
    secs = max(0.0, float(duration_sec))
    rep_count = max(0, int(reps))

    # Load boosts effective intensity MET slightly (e.g. +1.5 MET at 100% bodyweight load)
    load_ratio = load / weight
    effective_met = profile.met * (1.0 + min(0.65, load_ratio * 0.45))

    kcal_met = effective_met * 3.5 * weight / 200.0 * (secs / 60.0)

    if profile.kcal_per_rep_base > 0 and rep_count > 0:
        weight_scale = weight / 70.0
        load_bonus = 1.0 + (load / 40.0) * 0.35
        kcal_reps = rep_count * profile.kcal_per_rep_base * weight_scale * load_bonus
        # If user did fast reps with short duration, don't undercount; blend smoothly
        kcal_total = max(kcal_met, 0.55 * kcal_met + 0.65 * kcal_reps)
    else:
        kcal_total = kcal_met

    return {
        "exercise_key": profile.key,
        "exercise_name": profile.name,
        "muscle_group": profile.muscle_group,
        "effective_met": round(effective_met, 2),
        "calories_kcal": round(kcal_total, 2),
        "volume_kg": round(rep_count * load, 1),
    }


def list_catalog() -> list[dict]:
    return [
        {
            "key": ex.key,
            "name": ex.name,
            "muscle_group": ex.muscle_group,
            "met": ex.met,
            "kcal_per_rep_base": ex.kcal_per_rep_base,
            "auto_pose_supported": ex.auto_pose_supported,
            "primary_joints": ex.primary_joints,
            "cue_down": ex.cue_down,
            "cue_up": ex.cue_up,
        }
        for ex in EXERCISES.values()
    ]
