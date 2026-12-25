# Kinesis AI — Autonomous Kinetic Workout & Calorie Engine

**Sarvam Year-End Hackathon · Track: Resolution 02 (Hit the Gym)**

**Kinesis AI** automatically detects the workout you're performing from your webcam (or uploaded gym video), counts your **reps** and **sets** automatically, calculates live **MET + mechanical-load calorie burn** against your workout target, and coaches you hands-free across **7 Indian languages** using **5 live Sarvam AI products**.

---

## Core Capabilities

- **Zero-Tap Auto-Workout Detection (30 FPS Browser Pose):** Runs MediaPipe Pose Landmarker locally with real-time skeleton & joint-angle telemetry, automatically classifying **Squats, Push-ups, Bicep Curls, Overhead Press, Jumping Jacks, and Lunges** without manual selection — plus **`glm5.3-flash` Vision** to identify any barbell, dumbbell, cable, or machine exercise on demand.
- **Automatic Rep & Set Segmentation:** Tracks live Range-of-Motion (ROM %), counts clean reps, and automatically logs completed sets to SQLite on an 8-second rest or whenever you switch exercises.
- **Live Calorie Burn Engine & Goal Ring:** Deterministic formula combining Compendium MET values, body weight, external load (`kg`), active duration, and per-rep mechanical work.
- **Calibrated Fatigue & Form-Breakdown Radar (`Sarvam Prism`):** Real-time System-1 calibrated probability gauge for form-breakdown risk, fatigue zone, readiness score, and next-set coaching call.
- **Hands-Free Multilingual Gym Voice Coach (`Saaras` + `Bulbul`):** Speak commands mid-workout (*"Add 20 kg dumbbell"*, *"How many calories burned?"*) and hear live cues in English, Hindi, Tamil, Telugu, Kannada, Marathi, or Bengali.

---

## Sarvam AI Stack (5 Live Products)

| Sarvam Product | Model / Endpoint | Role in Kinesis AI |
| :--- | :--- | :--- |
| **Token Factory Vision** | `glm5.3-flash` (`/v2/chat/completions`) | Snap-frame exercise & equipment detection + form score & biomechanical cue |
| **Sarvam Prism** | `sarvam-prism` (`/v2/systemone`) | Calibrated probabilities for form-breakdown risk (`noul`), fatigue zone (`choice`), readiness (`score`), and next-set call |
| **Bulbul TTS** | `bulbul:v3` (`text_to_speech.convert`) | Live multilingual voice spotter announcing detected workouts, set summaries, and audio recaps |
| **Saaras STT** | `saaras:v4` (`speech_to_text.transcribe`) | Code-mixed hands-free gym voice commands with fitness `keyterms` |
| **Sarvam 105B** | `sarvam-105b` (`/v2/chat/completions`) | Voice command intent routing + post-workout progressive overload brief & Indian high-protein recovery meal |

---

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Paste your SARVAM_API_KEY into .env

uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

- **No camera handy?** Click **Auto-Detect Demo** to watch live 33-point synthetic kinematics automatically switch across Squats → Bicep Curls → Overhead Press → Push-ups, auto-log sets & calories, and fire all 5 live Sarvam AI integrations.

---

## Automated End-to-End Test Suite

```bash
python test_e2e.py
```

Verifies the browser pose auto-classifier (Node.js), FastAPI + SQLite calorie persistence, and all 5 live Sarvam AI APIs (`sarvam-prism`, `bulbul:v3`, `saaras:v4`, `glm5.3-flash` Vision, and `sarvam-105b`).
