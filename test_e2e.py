"""End-to-end live integration test for Kinesis AI (FastAPI + SQLite + all 5 Sarvam APIs + JS Pose Engine)."""

from __future__ import annotations

import base64
import json
import socket
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).parent
PYTHON = sys.executable


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_test_png_b64() -> str:
    """Create a valid 64x64 dark PNG with a bright lime figure for Vision API testing."""
    w, h = 64, 64
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            # Simple stick figure silhouette
            is_fig = (
                (28 <= x <= 36 and 8 <= y <= 16)
                or (31 <= x <= 33 and 16 <= y <= 38)
                or (18 <= x <= 46 and 22 <= y <= 24)
                or (abs(x - (32 - (y - 38))) <= 2 and 38 <= y <= 58)
                or (abs(x - (32 + (y - 38))) <= 2 and 38 <= y <= 58)
            )
            if is_fig:
                raw.extend((200, 255, 0))
            else:
                raw.extend((10, 14, 20))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def test_pose_engine_js() -> None:
    print("1. Testing browser pose_engine.js auto-detection & rep counting via Node...", flush=True)
    js_test = r"""
import { AutoWorkoutEngine, generateSyntheticPose } from './static/pose_engine.js';

const exercises = ['squats', 'bicep_curls', 'shoulder_press', 'pushups', 'jumping_jacks'];
let switched = [];
let finishedSets = [];

const engine = new AutoWorkoutEngine({
  restThresholdSec: 8.0,
  onExerciseSwitch: (ex, conf) => switched.push({ ex, conf }),
  onSetAutoFinish: (s) => finishedSets.push(s),
});

let tMs = 1000;
for (const ex of exercises) {
  // Simulate 5 clean reps at ~2s/rep (30 fps -> 60 frames/rep = 300 frames)
  for (let frame = 0; frame < 300; frame++) {
    const phaseRad = (frame / 60) * Math.PI * 2;
    const lm = generateSyntheticPose(ex, phaseRad);
    engine.processLandmarks(lm, tMs);
    tMs += 33;
  }
}
engine.finishCurrentSet('done', tMs);

console.log(JSON.stringify({ switched, finishedSets }, null, 2));

const detectedKeys = switched.map(s => s.ex);
for (const ex of exercises) {
  if (!detectedKeys.includes(ex)) {
    throw new Error(`Auto-detector missed exercise: ${ex}. Detected: ${JSON.stringify(detectedKeys)}`);
  }
}
if (finishedSets.length < 5) {
  throw new Error(`Expected >= 5 auto-segmented sets, got ${finishedSets.length}`);
}
for (const s of finishedSets) {
  if (s.reps < 3) {
    throw new Error(`Too few reps counted for ${s.exercise}: ${s.reps}`);
  }
}
console.log('POSE_ENGINE_JS_PASS');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", js_test],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=20,
    )
    if proc.returncode != 0:
        raise AssertionError(f"pose_engine.js test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    print("   PASS: Auto-detected all 5 exercises (squats, bicep_curls, shoulder_press, pushups, jumping_jacks) & segmented sets!", flush=True)


def test_live_server_and_sarvam() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [PYTHON, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BASE_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.time() + 15
        while time.time() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate()
                raise AssertionError(f"Server exited early:\n{out}\n{err}")
            try:
                r = httpx.get(f"{base}/api/health", timeout=1.0)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)
        else:
            raise AssertionError("Server did not start in time")

        with httpx.Client(base_url=base, timeout=60.0) as client:
            # 2. Frontend & health
            print("2. Testing GET /, /api/health, /api/exercises...", flush=True)
            assert client.get("/").status_code == 200
            h = client.get("/api/health").json()
            assert h["status"] == "ok" and len(h["sarvam_products"]) == 5
            ex = client.get("/api/exercises").json()
            assert len(ex["exercises"]) >= 10
            print("   PASS: Health & catalog OK", flush=True)

            # 3. Session + Set logging + Calorie calculation
            print("3. Testing Session & Auto-Set Calorie Logging (SQLite)...", flush=True)
            sess = client.post("/api/sessions", json={"body_weight_kg": 75, "language_code": "en-IN"}).json()
            sid = sess["id"]
            s1 = client.post(
                f"/api/sessions/{sid}/sets",
                json={"exercise": "squats", "reps": 15, "duration_sec": 35, "body_weight_kg": 75, "load_kg": 20, "avg_rom_pct": 94},
            ).json()
            s2 = client.post(
                f"/api/sessions/{sid}/sets",
                json={"exercise": "pushups", "reps": 12, "duration_sec": 28, "body_weight_kg": 75, "load_kg": 0, "avg_rom_pct": 89},
            ).json()
            assert s1["set"]["calories_kcal"] > 0 and s2["session"]["total_sets"] == 2
            print(f"   PASS: Logged 2 sets, total_reps={s2['session']['total_reps']}, total_kcal={s2['session']['total_calories']}", flush=True)

            # 4. Sarvam Prism (System-1 Calibrated Probabilities)
            print("4. Testing LIVE Sarvam Prism (/api/sarvam/fatigue-prism)...", flush=True)
            prism = client.post(
                "/api/sarvam/fatigue-prism",
                json={
                    "exercise": "squats",
                    "set_number": 3,
                    "reps_completed": 14,
                    "avg_rom_pct": 76.0,
                    "rom_drop_pct": 18.0,
                    "avg_tempo_sec": 3.4,
                    "tempo_slowdown_ratio": 1.65,
                    "load_kg": 40.0,
                    "rest_before_set_sec": 35.0,
                    "total_session_calories": 48.0,
                    "total_session_reps": 42,
                },
            )
            assert prism.status_code == 200, prism.text
            pdata = prism.json()
            assert 0.0 <= pdata["form_breakdown_prob"] <= 1.0 and pdata["fatigue_state"]
            print(f"   PASS: Prism risk={pdata['form_breakdown_prob']}, fatigue={pdata['fatigue_state']}, call={pdata['recommended_action']}", flush=True)

            # 5. Sarvam Bulbul TTS (English + Hindi)
            print("5. Testing LIVE Sarvam Bulbul TTS (/api/sarvam/speak)...", flush=True)
            tts_en = client.post(
                "/api/sarvam/speak",
                json={"text": "Add twenty kilograms dumbbell and tell me how many calories I burned.", "language_code": "en-IN"},
            )
            assert tts_en.status_code == 200, tts_en.text
            wav_b64 = tts_en.json()["audio_base64"]
            wav_bytes = base64.b64decode(wav_b64)
            assert len(wav_bytes) > 5000

            tts_hi = client.post(
                "/api/sarvam/speak",
                json={"text": "शाबाश! पंद्रह स्क्वैट्स पूरे हुए।", "language_code": "hi-IN"},
            )
            assert tts_hi.status_code == 200 and len(base64.b64decode(tts_hi.json()["audio_base64"])) > 5000
            print(f"   PASS: Bulbul TTS generated EN ({len(wav_bytes)}B) & HI WAV audio!", flush=True)

            # 6. Sarvam Saaras STT + Sarvam 105B Voice Command (Round-trip using Bulbul's real WAV!)
            print("6. Testing LIVE Sarvam Saaras STT + Intent Router (/api/sarvam/voice-command)...", flush=True)
            vc = client.post(
                "/api/sarvam/voice-command",
                files={"audio": ("cmd.wav", wav_bytes, "audio/wav")},
                data={"language_code": "en-IN", "context_json": json.dumps({"total_calories": 25.4, "active_exercise": "squats"})},
            )
            assert vc.status_code == 200, vc.text
            vdata = vc.json()
            assert vdata["transcript"] and vdata["action"]
            print(f"   PASS: Saaras transcript={vdata['transcript']!r} -> action={vdata['action']}, load_kg={vdata['load_kg']}, reply={vdata['spoken_reply']!r}", flush=True)

            # 7. Sarvam GLM 5.3 Flash Vision (/api/sarvam/vision-detect)
            print("7. Testing LIVE Sarvam GLM 5.3 Flash Vision (/api/sarvam/vision-detect)...", flush=True)
            vis = client.post(
                "/api/sarvam/vision-detect",
                json={"image_data_uri": make_test_png_b64(), "pose_hint": "squats", "language_code": "en-IN"},
            )
            assert vis.status_code == 200, vis.text
            vis_data = vis.json()
            assert "exercise_key" in vis_data and "form_cue" in vis_data
            print(f"   PASS: Vision detected={vis_data['display_name']} ({vis_data['form_score']}/100) cue={vis_data['form_cue']!r}", flush=True)

            # 8. Sarvam 105B Post-Workout Coach Summary (/api/sessions/{id}/summary)
            print("8. Testing LIVE Sarvam 105B Post-Workout Coach (/api/sessions/{id}/summary)...", flush=True)
            summ = client.post(f"/api/sessions/{sid}/summary")
            assert summ.status_code == 200, summ.text
            sdata = summ.json()["summary"]
            assert sdata.get("headline") and sdata.get("recovery_meal_india")
            print(f"   PASS: Coach grade={sdata.get('performance_grade')} | {sdata.get('headline')!r} | Meal: {sdata.get('recovery_meal_india')!r}", flush=True)

        print("\n=== ALL 8 END-TO-END TESTS (INCLUDING ALL 5 LIVE SARVAM PRODUCTS) PASSED! ===")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    test_pose_engine_js()
    test_live_server_and_sarvam()
