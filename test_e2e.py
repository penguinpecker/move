"""End-to-end live test for Move v2 (Pure Wrist Biomarker & IMU Backend + 4 Live Sarvam AI Products)."""

from __future__ import annotations

import base64
import json
import httpx

BASE_URL = "http://127.0.0.1:8000"


def main():
    with httpx.Client(base_url=BASE_URL, timeout=60.0) as c:
        print("1. Checking /api/health (zero camera)...", flush=True)
        h = c.get("/api/health").json()
        assert h["status"] == "ok" and h["camera_used"] is False, h
        print("   PASS:", h["app"], h["mode"], flush=True)

        print("2. Creating Wear OS biomarker session & logging IMU sets...", flush=True)
        sess = c.post("/api/sessions", json={"body_weight_kg": 74, "age": 26, "device_model": "Samsung Galaxy Watch 7"}).json()
        sid = sess["id"]
        s1 = c.post(
            f"/api/sessions/{sid}/sets",
            json={
                "workout": "bicep_curls",
                "reps": 12,
                "duration_sec": 34,
                "avg_hr_bpm": 134,
                "peak_hr_bpm": 146,
                "hrv_rmssd_ms": 51,
                "velocity_loss_pct": 14.5,
                "gyro_stability_score": 93,
                "load_kg": 15,
            },
        ).json()
        s2 = c.post(
            f"/api/sessions/{sid}/sets",
            json={
                "workout": "overhead_press",
                "reps": 10,
                "duration_sec": 30,
                "avg_hr_bpm": 152,
                "peak_hr_bpm": 165,
                "hrv_rmssd_ms": 38,
                "velocity_loss_pct": 23.0,
                "gyro_stability_score": 84,
                "load_kg": 20,
            },
        ).json()
        assert s1["biomarkers"]["calories_kcal"] > 0 and s2["session"]["total_sets"] == 2
        print(f"   PASS: Keytel HR + load calories={s2['session']['total_calories']} kcal, peak_hr={s2['session']['peak_hr_bpm']} bpm", flush=True)

        print("3. Testing LIVE Sarvam Prism (/api/sarvam/fatigue-prism)...", flush=True)
        prism = c.post(
            "/api/sarvam/fatigue-prism",
            json={
                "workout": "overhead_press",
                "set_number": 3,
                "reps_completed": 10,
                "hr_bpm": 164,
                "hr_zone": 4,
                "hrv_rmssd_ms": 34,
                "velocity_loss_pct": 24.5,
                "gyro_stability_score": 81,
                "load_kg": 20,
                "total_session_calories": 42.5,
                "total_session_reps": 32,
            },
        ).json()
        assert 0.0 <= prism["fatigue_risk_prob"] <= 1.0 and prism["biomarker_zone"]
        print(f"   PASS: Prism risk={prism['fatigue_risk_prob']} | zone={prism['biomarker_zone']} | call={prism['next_set_call']}", flush=True)

        print("4. Testing LIVE Sarvam Bulbul TTS (/api/sarvam/speak)...", flush=True)
        tts = c.post(
            "/api/sarvam/speak",
            json={"text": "Set dumbbell load to twenty kilograms and tell me my heart rate.", "language_code": "en-IN"},
        ).json()
        wav = base64.b64decode(tts["audio_base64"])
        assert len(wav) > 5000
        print(f"   PASS: Bulbul generated {len(wav)}B WAV cue", flush=True)

        print("5. Testing LIVE Sarvam Saaras STT + Intent (/api/sarvam/voice-command)...", flush=True)
        vc = c.post(
            "/api/sarvam/voice-command",
            files={"audio": ("cmd.wav", wav, "audio/wav")},
            data={"language_code": "en-IN", "context_json": json.dumps({"hr_bpm": 152, "calories": 42.5})},
        ).json()
        assert vc["transcript"] and vc["spoken_reply"]
        print(f"   PASS: Saaras={vc['transcript']!r} -> load_kg={vc['load_kg']}, reply={vc['spoken_reply']!r}", flush=True)

        print("6. Testing LIVE Sarvam 105B Sports-Science Summary (/api/sessions/{id}/summary)...", flush=True)
        summ = c.post(f"/api/sessions/{sid}/summary").json()["summary"]
        assert summ.get("headline") and summ.get("cns_recovery_hours")
        print(f"   PASS: Grade={summ['performance_grade']} | CNS Recovery={summ['cns_recovery_hours']}h | {summ['headline']!r}", flush=True)

    print("\n=== ALL 6 MOVE v2 BIOMARKER & SARVAM AI TESTS PASSED! ===")


if __name__ == "__main__":
    main()
