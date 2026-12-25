"""Live Sarvam AI service layer for Move (Wear OS / Watch Sensor & Biomarker Edition).

Zero camera dependency. Chains 4 live Sarvam AI products purpose-built for wrist wearables:
1. sarvam-prism (/v2/systemone) — Calibrated biomarker fatigue, HRR readiness & VBT velocity-loss risk
2. bulbul:v3 (TTS) — Crisp multilingual earbud coaching cues (7 Indian languages)
3. saaras:v4 (STT) — Tap-to-speak wrist gym voice commands (Hinglish/Indic code-mix)
4. sarvam-105b (/v2/chat/completions) — Voice intent routing + sports-science biomarker recovery brief
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from sarvamai import SarvamAI


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


LANGUAGE_SPEAKERS = {
    "en-IN": ("en-IN", "shubh"),
    "hi-IN": ("hi-IN", "aditya"),
    "ta-IN": ("ta-IN", "vijay"),
    "te-IN": ("te-IN", "gokul"),
    "kn-IN": ("kn-IN", "mani"),
    "mr-IN": ("mr-IN", "rohan"),
    "bn-IN": ("bn-IN", "dev"),
}


def _extract_json(text: str) -> Dict[str, Any]:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*\n(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
    if m:
        raw = m.group(1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        raw = raw[start : end + 1]
    return json.loads(raw)


class SarvamWatchServices:
    def __init__(self, api_key: str):
        self.client = SarvamAI(api_subscription_key=api_key, timeout=90.0)

    # 1. System-1 Calibrated Biomarker & VBT Fatigue Engine (sarvam-prism)
    def prism_biomarker_check(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        resp = self.client.decisions.create(
            model="sarvam-prism",
            state=telemetry,
            questions={
                "fatigue_overload_risk": {
                    "type": "noul",
                    "instructions": (
                        "Using wrist biomarkers (heart rate BPM, HR zone, HRV RMSSD drop, "
                        "concentric velocity loss percentage from accelerometer, gyro stability jitter, "
                        "and cumulative sets), is the athlete approaching excessive central/muscular fatigue "
                        "or technical breakdown?"
                    ),
                },
                "biomarker_zone": {
                    "type": "choice",
                    "instructions": "Classify the athlete's real-time physiological training zone from HR, HRV, and IMU velocity loss.",
                    "criteria": {
                        "recovered_fresh": "HR in Zone 1-2, strong HRV (>55ms), <10% velocity loss.",
                        "hypertrophy_sweet_spot": "HR Zone 3-4, controlled 10-20% velocity loss, crisp gyro stability.",
                        "near_failure": "Velocity loss >20% or HR Zone 4-5 with dropping HRV (<40ms); close to technical failure.",
                        "cardio_redline": "Sustained HR >90% max or severe gyro instability / >30% velocity drop; stop and recover.",
                    },
                },
                "next_set_call": {
                    "type": "choice",
                    "instructions": "Select the optimal immediate watch coaching call for the athlete's earbuds.",
                    "criteria": {
                        "push_next_set": "Biomarkers recovered; start next set now.",
                        "add_weight": "Low HR strain and <8% velocity loss; increase load next set.",
                        "rest_60s_hrr": "Wait 45-60 seconds for Heart Rate Recovery before next set.",
                        "drop_weight_or_stop": "High fatigue/redline risk; drop load 15% or end exercise.",
                    },
                },
                "readiness_score": {
                    "type": "score",
                    "instructions": "Score live athletic readiness from 1 (exhausted/redline) to 5 (peak primed).",
                    "criteria": [
                        "1 - Redline fatigue, recover immediately",
                        "2 - High strain, extend rest or lower load",
                        "3 - Working hard, maintain strict tempo",
                        "4 - Primed hypertrophy zone, strong output",
                        "5 - Peak fresh power and crisp stability",
                    ],
                },
            },
        )

        answers_out: Dict[str, Any] = {}
        for qid, ans in resp.answers.items():
            answers_out[qid] = ans.model_dump() if hasattr(ans, "model_dump") else dict(ans)

        fb = answers_out.get("fatigue_overload_risk", {})
        fatigue_prob = float(fb.get("noul", 0.0))

        bz = answers_out.get("biomarker_zone", {})
        bz_probs = bz.get("probabilities") or {}
        top_zone = bz.get("choice") or (max(bz_probs, key=bz_probs.get) if bz_probs else "hypertrophy_sweet_spot")

        nc = answers_out.get("next_set_call", {})
        nc_probs = nc.get("probabilities") or {}
        top_call = nc.get("choice") or (max(nc_probs, key=nc_probs.get) if nc_probs else "push_next_set")

        rd = answers_out.get("readiness_score", {})

        return {
            "model": "sarvam-prism",
            "fatigue_risk_prob": round(fatigue_prob, 4),
            "biomarker_zone": top_zone,
            "zone_probabilities": bz_probs,
            "next_set_call": top_call,
            "call_probabilities": nc_probs,
            "readiness_score": rd.get("score", 4.0),
        }

    # 2. Multilingual Watch/Earbud Voice Spotter (bulbul:v3)
    def speak_cue(self, text: str, language_code: str = "en-IN", pace: float = 1.08) -> Dict[str, Any]:
        lang, speaker = LANGUAGE_SPEAKERS.get(language_code, ("en-IN", "shubh"))
        clean_text = (text or "Heart rate recovered. Ready for your next set.").strip()[:360]
        resp = self.client.text_to_speech.convert(
            text=clean_text,
            language_code=lang,
            speaker=speaker,
            model="bulbul:v3",
            pace=max(0.7, min(1.4, float(pace))),
            enable_preprocessing=True,
            output_audio_codec="wav",
            speech_sample_rate=22050,
        )
        audio_b64 = resp.audios[0] if resp.audios else ""
        return {
            "model": "bulbul:v3",
            "language_code": lang,
            "speaker": speaker,
            "audio_base64": audio_b64,
            "mime_type": "audio/wav",
        }

    # 3. Tap-to-Speak Wrist Voice Command (saaras:v4 + sarvam-105b)
    def process_voice_command(
        self,
        audio_bytes: bytes,
        filename: str = "watch_cmd.m4a",
        language_code: str = "unknown",
        current_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        stt_resp = self.client.speech_to_text.transcribe(
            file=(filename, audio_bytes),
            model="saaras:v4",
            mode="codemix",
            language_code=language_code,
            keyterms=[
                "bicep curls",
                "overhead press",
                "bench press",
                "pushups",
                "squats",
                "lateral raises",
                "kilograms",
                "kg",
                "heart rate",
                "calories",
                "fatigue",
                "set",
                "Hindi",
                "English",
                "Tamil",
            ],
        )
        transcript = getattr(stt_resp, "transcript", "") or ""
        detected_lang = getattr(stt_resp, "language_code", None) or "en-IN"

        intent_prompt = (
            "You are the wrist voice assistant on a smartwatch fitness app named Move.\n"
            f"User spoke into their watch: {transcript!r}\n"
            f"Live watch biomarkers & workout state: {json.dumps(current_context or {})}\n"
            "Return STRICT JSON ONLY:\n"
            "{\n"
            '  "action": "set_weight | finish_set | query_biomarkers | switch_language | check_fatigue | chat",\n'
            '  "load_kg": number or null,\n'
            '  "language_code": "en-IN|hi-IN|ta-IN|te-IN|kn-IN|mr-IN|bn-IN" or null,\n'
            '  "spoken_reply": "Ultra-short crisp earbud reply (<= 18 words) in user language/Hinglish."\n'
            "}"
        )
        chat_resp = self.client.chat.completions_v2(
            model="sarvam-105b",
            reasoning_effort="none",
            max_tokens=512,
            messages=[{"role": "user", "content": intent_prompt}],
        )
        parsed = _extract_json(chat_resp.choices[0].message.content or "{}")
        return {
            "stt_model": "saaras:v4",
            "llm_model": "sarvam-105b",
            "transcript": transcript,
            "detected_language": detected_lang,
            "action": parsed.get("action", "chat"),
            "load_kg": parsed.get("load_kg"),
            "language_code": parsed.get("language_code"),
            "spoken_reply": parsed.get("spoken_reply") or f"Logged: {transcript}",
        }

    # 4. Post-Workout Sports-Science Biomarker Recovery Brief (sarvam-105b)
    def generate_biomarker_summary(self, session: Dict[str, Any]) -> Dict[str, Any]:
        prompt = (
            "You are a sports-science wearable physiologist analyzing a smartwatch IMU + HR/HRV workout session.\n"
            f"Session Telemetry JSON:\n{json.dumps(session, indent=2)}\n\n"
            "Return STRICT JSON ONLY:\n"
            "{\n"
            '  "headline": "Punchy 4-7 word session title",\n'
            '  "performance_grade": "S | A+ | A | B+ | B | C",\n'
            '  "cns_recovery_hours": integer between 12 and 48,\n'
            '  "highlights": ["3 crisp biomarker-backed insights mentioning HR, velocity loss, and kcal"],\n'
            '  "next_session_plan": ["2 specific progressive overload targets"],\n'
            '  "recovery_meal_india": "One practical Indian high-protein recovery meal with protein grams",\n'
            '  "voice_recap": "Crisp 2-sentence earbud recap (<= 30 words)"\n'
            "}"
        )
        resp = self.client.chat.completions_v2(
            model="sarvam-105b",
            reasoning_effort="none",
            max_tokens=1536,
            messages=[{"role": "user", "content": prompt}],
        )
        parsed = _extract_json(resp.choices[0].message.content or "{}")
        parsed["model"] = "sarvam-105b"
        return parsed
