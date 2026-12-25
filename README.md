# Move

**Zero-camera smartwatch workout auto-detector, rep/set counter, and clinical biomarker calorie engine — built natively for Samsung Galaxy Watch (Wear OS) + Sarvam AI.**

Built for the **Sarvam Year-End Hackathon · Track: Resolution 02 (Hit the Gym)**.

---

## Why Wrist Sensors + Biomarkers (Zero Camera)

Nobody props up a phone camera in a crowded gym. **Move** runs natively on Wear OS (Samsung Galaxy Watch) using your wrist's real **50 Hz 3-axis Accelerometer + Gyroscope + PPG Heart Rate / HRV** sensors:

- **On-Watch 50 Hz DSP Auto-Classifier (`SensorEngine.java`):** Automatically detects **Bicep Curls, Overhead Press, Bench / Push-ups, Squats, Lateral Raises, and HIIT / Sprint** purely from wrist linear acceleration + angular velocity signatures — zero manual workout selection.
- **Velocity-Based Training (VBT) + Auto-Set Tracking:** Counts every rep with subtle wrist haptics, measures **concentric velocity loss %** & gyro stability across each set, and auto-logs completed sets on rest or exercise switch.
- **Clinical Keytel Biomarker Calorie Engine (`calories.py`):** Computes real-time calorie burn using your live **Heart Rate (BPM)**, **HR Zone (Z1–Z5)**, body weight, age, and external load (`kg`) via the peer-reviewed Keytel Heart-Rate Energy Expenditure equation.
- **Pure-OLED Circular Watch UI (`WatchDialView.java`):** 60 FPS hardware-rendered bezel arcs (Calorie Goal + HR Zone), giant tabular rep counter, live 50 Hz IMU oscilloscope, and Sarvam Prism fatigue readout — zero WebView, zero clutter.

---

## Sarvam AI Stack (4 Live Wrist-Native Products)

| Sarvam Product | Model / Endpoint | Role in Move |
| :--- | :--- | :--- |
| **Sarvam Prism** | `sarvam-prism` (`/v2/systemone`) | Calibrated probabilities on HR, HRV, and VBT velocity loss → Fatigue Risk %, Biomarker Zone, Readiness Score, and Next-Set Call |
| **Bulbul TTS** | `bulbul:v3` (`text_to_speech.convert`) | Multilingual earbud coaching cues in English, Hindi, Tamil, Telugu, Kannada, Marathi, and Bengali |
| **Saaras STT** | `saaras:v4` (`speech_to_text.transcribe`) | Tap-to-speak wrist gym commands (*"20 kg dumbbells"*, *"How many calories burned?"*) |
| **Sarvam 105B** | `sarvam-105b` (`/v2/chat/completions`) | Voice intent routing + post-workout CNS recovery hours, progressive overload plan, and Indian high-protein meal |

---

## Run & Build

### 1. Start the Sarvam Biomarker Backend
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add SARVAM_API_KEY
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

### 2. Build & Install Native Wear OS / Android APK
```bash
./android/build_apk.sh
adb install -r android/dist/move-debug.apk
adb shell am start -n com.move.app/.MainActivity
```

### 3. Run Live Integration Tests
```bash
python test_e2e.py
```
