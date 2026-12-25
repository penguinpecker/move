"""Live Sarvam AI service layer chaining 5 Sarvam products:
1. glm5.3-flash (Multimodal Vision exercise + equipment + form critique)
2. sarvam-prism (System-1 calibrated probability fatigue & form-risk gauge)
3. bulbul:v3 (Multilingual Indic/English voice spotter TTS)
4. saaras:v4 (Hands-free code-mixed gym voice command STT)
5. sarvam-105b (Post-workout progressive overload coach + intent parsing)
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from sarvamai import SarvamAI

from calories import get_exercise_profile, normalize_exercise_key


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


class SarvamGymServices:
    def __init__(self, api_key: str):
        self.client = SarvamAI(api_subscription_key=api_key, timeout=90.0)

    # 1. Multimodal Vision Auto-Detection & Form Critique (glm5.3-flash)
    def vision_analyze_frame(
        self,
        image_data_uri: str,
        pose_hint: Optional[str] = None,
        language_code: str = "en-IN",
    ) -> Dict[str, Any]:
        if not image_data_uri.startswith("data:image/"):
            image_data_uri = f"data:image/jpeg;base64,{image_data_uri}"

        prompt = (
            "You are an expert strength & conditioning biomechanics coach analyzing a live gym camera frame.\n"
            f"Pose heuristic hint (may be uncertain or idle): {pose_hint or 'none'}.\n"
            f"Reply coaching cue in natural language matching locale `{language_code}` (keep concise, <= 14 words, no emojis).\n"
            "Return STRICT JSON ONLY with keys:\n"
            "{\n"
            '  "exercise": "snake_case name e.g. squats, pushups, bicep_curls, shoulder_press, jumping_jacks, lunges, deadlifts, bench_press, pullups, kettlebell_swings, plank, or resting",\n'
            '  "display_name": "Human readable exercise name",\n'
            '  "equipment": "bodyweight | dumbbells | barbell | kettlebell | cable | machine | none",\n'
            '  "confidence": 0.0 to 1.0,\n'
            '  "estimated_met": float between 2.0 and 12.0,\n'
            '  "form_score": integer 0 to 100,\n'
            '  "form_cue": "One crisp actionable coaching cue"\n'
            "}"
        )

        resp = self.client.chat.completions_v2(
            model="glm5.3-flash",
            reasoning_effort="low",
            max_tokens=1024,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_data_uri}},
                    ],
                }
            ],
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = _extract_json(raw)
        ex_key = normalize_exercise_key(str(parsed.get("exercise", "resting")))
        profile = get_exercise_profile(ex_key, custom_met=parsed.get("estimated_met"))
        return {
            "model": "glm5.3-flash",
            "exercise_key": ex_key,
            "display_name": parsed.get("display_name") or profile.name,
            "equipment": parsed.get("equipment", "bodyweight"),
            "confidence": round(float(parsed.get("confidence", 0.75)), 2),
            "estimated_met": round(float(parsed.get("estimated_met") or profile.met), 2),
            "form_score": max(0, min(100, int(parsed.get("form_score", 85)))),
            "form_cue": str(parsed.get("form_cue") or profile.cue_down),
        }

    # 2. System-1 Calibrated Fatigue & Form-Risk Decision Engine (sarvam-prism)
    def prism_fatigue_assessment(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        resp = self.client.decisions.create(
            model="sarvam-prism",
            state=telemetry,
            questions={
                "form_breakdown_risk": {
                    "type": "noul",
                    "instructions": (
                        "Based on rep count, tempo slowdown ratio, range-of-motion percentage, "
                        "load, and cumulative session fatigue, is the athlete at elevated risk of form breakdown on the next reps?"
                    ),
                },
                "fatigue_state": {
                    "type": "choice",
                    "instructions": "Classify the athlete's current muscular fatigue zone during this workout.",
                    "criteria": {
                        "fresh": "High ROM (>90%), steady tempo, low accumulated fatigue.",
                        "optimal_stimulus": "Solid ROM (80-95%), moderate effort, ideal hypertrophy/strength zone.",
                        "near_failure": "Slowing tempo, dropping ROM (<80%), high exertion, approaching technical failure.",
                        "overreaching": "Severe ROM drop or stalled tempo; rest or load reduction needed for safety.",
                    },
                },
                "recommended_action": {
                    "type": "choice",
                    "instructions": "Pick the best immediate coaching call for the athlete's next set.",
                    "criteria": {
                        "continue_pushing": "Maintain current pace and finish target reps.",
                        "increase_load": "Movement looks effortless; increase weight or reps next set.",
                        "take_rest": "Finish set and take 60-90s recovery before next set.",
                        "drop_weight_or_stop": "Reduce weight or switch muscle group to preserve clean biomechanics.",
                    },
                },
                "readiness_score": {
                    "type": "score",
                    "instructions": "Rate current movement quality and readiness on a 5-point scale.",
                    "criteria": [
                        "1 - Compromised form, stop and recover",
                        "2 - High fatigue, simplify or reduce load",
                        "3 - Moderate fatigue, stay focused on tempo",
                        "4 - Strong controlled reps, optimal training zone",
                        "5 - Peak crisp biomechanics and high energy",
                    ],
                },
            },
        )

        # Normalize pydantic answer structure cleanly
        answers_out: Dict[str, Any] = {}
        for qid, ans in resp.answers.items():
            dumped = ans.model_dump() if hasattr(ans, "model_dump") else dict(ans)
            answers_out[qid] = dumped

        # Extract exact typed System-1 fields (Noul.noul, Choice.choice, Score.score)
        fb = answers_out.get("form_breakdown_risk", {})
        breakdown_prob = float(fb.get("noul", 0.0))

        fat = answers_out.get("fatigue_state", {})
        fat_probs = fat.get("probabilities") or {}
        top_fatigue = fat.get("choice") or (max(fat_probs, key=fat_probs.get) if fat_probs else "optimal_stimulus")

        act = answers_out.get("recommended_action", {})
        act_probs = act.get("probabilities") or {}
        top_action = act.get("choice") or (max(act_probs, key=act_probs.get) if act_probs else "continue_pushing")

        return {
            "model": "sarvam-prism",
            "form_breakdown_prob": round(breakdown_prob, 4),
            "fatigue_state": top_fatigue,
            "fatigue_probabilities": fat_probs,
            "recommended_action": top_action,
            "action_probabilities": act_probs,
            "readiness": answers_out.get("readiness_score", {}),
            "raw_answers": answers_out,
        }

    # 3. Multilingual Voice Spotter (bulbul:v3)
    def speak_cue(self, text: str, language_code: str = "en-IN", pace: float = 1.05) -> Dict[str, Any]:
        lang, speaker = LANGUAGE_SPEAKERS.get(language_code, ("en-IN", "shubh"))
        clean_text = (text or "Keep pushing, great form!").strip()[:400]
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

    # 4. Hands-Free Gym Voice Command (saaras:v4 + sarvam-105b intent extraction)
    def process_voice_command(
        self,
        audio_bytes: bytes,
        filename: str = "command.webm",
        language_code: str = "unknown",
        current_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        stt_resp = self.client.speech_to_text.transcribe(
            file=(filename, audio_bytes),
            model="saaras:v4",
            mode="codemix",
            language_code=language_code,
            keyterms=[
                "squats",
                "pushups",
                "bicep curls",
                "shoulder press",
                "lunges",
                "jumping jacks",
                "kilograms",
                "kg",
                "calories",
                "set",
                "reps",
                "rest",
                "Hindi",
                "English",
                "Tamil",
            ],
        )
        transcript = getattr(stt_resp, "transcript", "") or ""
        detected_lang = getattr(stt_resp, "language_code", None) or "en-IN"

        intent_prompt = (
            "You are a hands-free gym voice command router for Kinesis AI.\n"
            f"User said: {transcript!r}\n"
            f"Current workout telemetry: {json.dumps(current_context or {})}\n"
            "Return STRICT JSON ONLY with keys:\n"
            "{\n"
            '  "action": "set_weight | finish_set | set_exercise | query_stats | switch_language | vision_check | start_rest | chat",\n'
            '  "load_kg": number or null,\n'
            '  "exercise_key": "squats|pushups|bicep_curls|shoulder_press|jumping_jacks|lunges" or null,\n'
            '  "language_code": "en-IN|hi-IN|ta-IN|te-IN|kn-IN|mr-IN|bn-IN" or null,\n'
            '  "spoken_reply": "Short punchy spoken response (<= 22 words) in the user language/Hinglish confirming the action or answering their stat question."\n'
            "}"
        )

        chat_resp = self.client.chat.completions_v2(
            model="sarvam-105b",
            reasoning_effort="none",
            max_tokens=1024,
            messages=[{"role": "user", "content": intent_prompt}],
        )
        raw = chat_resp.choices[0].message.content or "{}"
        parsed = _extract_json(raw)
        return {
            "stt_model": "saaras:v4",
            "llm_model": "sarvam-105b",
            "transcript": transcript,
            "detected_language": detected_lang,
            "action": parsed.get("action", "chat"),
            "load_kg": parsed.get("load_kg"),
            "exercise_key": parsed.get("exercise_key"),
            "language_code": parsed.get("language_code"),
            "spoken_reply": parsed.get("spoken_reply") or f"Got it: {transcript}",
        }

    # 5. Post-Workout Progressive Overload Coach (sarvam-105b)
    def generate_workout_summary(self, session: Dict[str, Any]) -> Dict[str, Any]:
        prompt = (
            "You are an elite strength & conditioning coach generating a concise post-workout brief.\n"
            f"Session JSON:\n{json.dumps(session, indent=2)}\n\n"
            "Return STRICT JSON ONLY with keys:\n"
            "{\n"
            '  "headline": "Short punchy 5-8 word session title",\n'
            '  "performance_grade": "S | A+ | A | B+ | B | C",\n'
            '  "highlights": ["3 short data-backed bullet strings"],\n'
            '  "next_session_plan": ["2-3 specific progressive overload targets for next workout"],\n'
            '  "recovery_meal_india": "One practical high-protein Indian post-workout meal with approx protein grams",\n'
            '  "voice_recap": "Crisp 2-sentence spoken recap (<= 35 words) suitable for TTS playback"\n'
            "}"
        )
        resp = self.client.chat.completions_v2(
            model="sarvam-105b",
            reasoning_effort="none",
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = _extract_json(raw)
        parsed["model"] = "sarvam-105b"
        return parsed
