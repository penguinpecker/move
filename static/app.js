import {
  AutoWorkoutEngine,
  EXERCISE_META,
  POSE_CONNECTIONS,
  estimateCaloriesLocal,
  generateSyntheticPose,
} from "./pose_engine.js";

const $ = (id) => document.getElementById(id);

const state = {
  sessionId: null,
  sessionSets: [],
  loggedCalories: 0,
  loggedReps: 0,
  customMet: null,
  mode: "idle", // 'camera' | 'video' | 'demo' | 'idle'
  poseLandmarker: null,
  poseLoading: false,
  rafId: null,
  mediaStream: null,
  voiceEnabled: true,
  isSpeaking: false,
  audioQueue: [],
  recorder: null,
  audioChunks: [],
  demoStartMs: 0,
  lastPrismRepMark: 0,
  lastPrismData: null,
};

const engine = new AutoWorkoutEngine({
  restThresholdSec: 8.0,
  onExerciseSwitch(exKey, conf) {
    const meta = EXERCISE_META[exKey] || { name: exKey };
    pushFeed("system", "AUTO-DETECT", `Locked onto ${meta.name} (${Math.round(conf * 100)}% confidence)`);
    highlightExerciseChip(exKey);
    if (state.voiceEnabled) {
      const lang = $("langSelect").value;
      const line =
        lang === "hi-IN"
          ? `${meta.name} शुरू। फॉर्म सही रखें।`
          : `Detected ${meta.name}. Let's go!`;
      speakViaSarvam(line);
    }
  },
  onRepComplete(repInfo) {
    $("kpiReps").textContent = String(repInfo.reps);
    // Trigger live Sarvam Prism fatigue assessment every 5 reps
    if (repInfo.reps > 0 && repInfo.reps % 5 === 0 && repInfo.reps !== state.lastPrismRepMark) {
      state.lastPrismRepMark = repInfo.reps;
      runPrismCheck(repInfo);
    }
  },
  async onSetAutoFinish(setPayload) {
    state.lastPrismRepMark = 0;
    await persistSetToBackend(setPayload);
  },
});

// ---------------- Session & API Helpers ---------------- //

async function ensureSession() {
  if (state.sessionId) return state.sessionId;
  const res = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      body_weight_kg: Number($("weightInput").value) || 72,
      language_code: $("langSelect").value,
    }),
  });
  const data = await res.json();
  state.sessionId = data.id;
  $("sessionBadge").textContent = `SESSION #${data.id}`;
  return data.id;
}

async function persistSetToBackend(setPayload) {
  const sid = await ensureSession();
  const bodyWeight = Number($("weightInput").value) || 72;
  const loadKg = Number($("loadInput").value) || 0;

  const res = await fetch(`/api/sessions/${sid}/sets`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      exercise: setPayload.exercise,
      reps: setPayload.reps,
      duration_sec: setPayload.duration_sec,
      body_weight_kg: bodyWeight,
      load_kg: loadKg,
      custom_met: state.customMet,
      detection_source: engine.manualLock ? "manual_pose" : state.mode === "demo" ? "demo_auto" : "pose_auto",
      avg_rom_pct: setPayload.avg_rom_pct,
      avg_tempo_sec: setPayload.avg_tempo_sec,
      prism_fatigue_state: state.lastPrismData?.fatigue_state || null,
      prism_breakdown_risk: state.lastPrismData?.form_breakdown_prob ?? null,
    }),
  });

  if (!res.ok) return;
  const data = await res.json();
  state.sessionSets = data.session.sets || [];
  state.loggedCalories = data.session.total_calories || 0;
  state.loggedReps = data.session.total_reps || 0;

  renderSetsTable();
  $("kpiSets").textContent = String(state.sessionSets.length);
  $("kpiReps").textContent = "0";
  $("kpiTotalReps").textContent = String(state.loggedReps);
  updateCalorieRing(state.loggedCalories);
  loadSessionHistory();

  const s = data.set;
  pushFeed(
    "system",
    `SET #${s.set_number} LOGGED`,
    `${s.exercise_name}: ${s.reps} reps${s.load_kg > 0 ? ` @ ${s.load_kg}kg` : ""} — ${s.calories_kcal.toFixed(1)} kcal burned (${Math.round(s.avg_rom_pct)}% ROM)`
  );

  if (state.voiceEnabled) {
    const lang = $("langSelect").value;
    const cue =
      lang === "hi-IN"
        ? `सेट ${s.set_number} पूरा! ${s.reps} रेप्स, ${s.calories_kcal.toFixed(1)} कैलोरी बर्न।`
        : `Set ${s.set_number} complete. ${s.reps} ${s.exercise_name}, ${s.calories_kcal.toFixed(1)} calories burned.`;
    speakViaSarvam(cue);
  }
}

// ---------------- Sarvam AI Endpoints ---------------- //

async function speakViaSarvam(text) {
  if (!state.voiceEnabled || !text) return;
  state.audioQueue.push(text);
  if (state.isSpeaking) return;

  while (state.audioQueue.length > 0) {
    state.isSpeaking = true;
    const nextText = state.audioQueue.shift();
    try {
      const res = await fetch("/api/sarvam/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: nextText,
          language_code: $("langSelect").value,
          pace: 1.06,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.audio_base64) {
          await playBase64Wav(data.audio_base64);
        }
      }
    } catch (err) {
      console.warn("Bulbul TTS skipped:", err);
    }
    state.isSpeaking = false;
  }
}

function playBase64Wav(b64) {
  return new Promise((resolve) => {
    const audio = new Audio(`data:audio/wav;base64,${b64}`);
    audio.onended = resolve;
    audio.onerror = resolve;
    audio.play().catch(resolve);
  });
}

async function runPrismCheck(repInfo = null) {
  const ex = repInfo?.exercise || engine.activeExercise || "squats";
  const reps = repInfo?.reps || engine.currentReps || 8;
  const avgRom = engine.repRoms.length
    ? engine.repRoms.reduce((a, b) => a + b, 0) / engine.repRoms.length
    : 90;
  const romDrop =
    engine.repRoms.length >= 3
      ? Math.max(0, engine.repRoms[0] - engine.repRoms[engine.repRoms.length - 1])
      : 4;
  const avgTempo = engine.repDurations.length
    ? engine.repDurations.reduce((a, b) => a + b, 0) / engine.repDurations.length
    : 2.1;

  $("prismBtn").disabled = true;
  $("prismBtn").textContent = "Scoring...";
  try {
    const res = await fetch("/api/sarvam/fatigue-prism", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        exercise: ex,
        set_number: state.sessionSets.length + 1,
        reps_completed: reps,
        avg_rom_pct: Number(avgRom.toFixed(1)),
        rom_drop_pct: Number(romDrop.toFixed(1)),
        avg_tempo_sec: Number(avgTempo.toFixed(2)),
        tempo_slowdown_ratio: 1.08,
        load_kg: Number($("loadInput").value) || 0,
        rest_before_set_sec: 55,
        total_session_calories: state.loggedCalories,
        total_session_reps: state.loggedReps + reps,
      }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    state.lastPrismData = data;
    renderPrism(data);
  } catch (err) {
    pushFeed("system", "PRISM ERROR", String(err));
  } finally {
    $("prismBtn").disabled = false;
    $("prismBtn").textContent = "Run Prism";
  }
}

function renderPrism(data) {
  const riskPct = Math.round((data.form_breakdown_prob || 0) * 100);
  $("prismRiskPct").textContent = `${riskPct}%`;
  const fill = $("prismMeterFill");
  fill.style.width = `${Math.max(4, riskPct)}%`;
  fill.style.background =
    riskPct >= 65 ? "var(--red)" : riskPct >= 35 ? "var(--amber)" : "var(--green)";

  $("prismFatigue").textContent = String(data.fatigue_state || "—").replace(/_/g, " ");
  $("prismAction").textContent = String(data.recommended_action || "—").replace(/_/g, " ");
  pushFeed(
    "system",
    "SARVAM PRISM",
    `Form-breakdown risk ${riskPct}% | Zone: ${data.fatigue_state} | Call: ${data.recommended_action}`
  );
}

async function runVisionSnap() {
  const canvas = $("overlayCanvas");
  const video = $("videoEl");
  const snapCanvas = document.createElement("canvas");
  snapCanvas.width = 640;
  snapCanvas.height = 400;
  const ctx = snapCanvas.getContext("2d");

  if (state.mode === "camera" || state.mode === "video") {
    ctx.drawImage(video, 0, 0, snapCanvas.width, snapCanvas.height);
    ctx.drawImage(canvas, 0, 0, snapCanvas.width, snapCanvas.height);
  } else {
    ctx.fillStyle = "#080a0d";
    ctx.fillRect(0, 0, snapCanvas.width, snapCanvas.height);
    ctx.drawImage(canvas, 0, 0, snapCanvas.width, snapCanvas.height);
  }
  const dataUri = snapCanvas.toDataURL("image/jpeg", 0.78);

  $("visionBtn").disabled = true;
  $("visionBtn").textContent = "Analyzing...";
  try {
    const res = await fetch("/api/sarvam/vision-detect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        image_data_uri: dataUri,
        pose_hint: engine.activeExercise || "unknown",
        language_code: $("langSelect").value,
      }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    state.customMet = data.estimated_met;
    pushFeed(
      "vision",
      `GLM 5.3 FLASH VISION (${data.form_score}/100)`,
      `${data.display_name} [${data.equipment}] · MET ${data.estimated_met} — "${data.form_cue}"`
    );
    if (data.exercise_key && EXERCISE_META[data.exercise_key] && !engine.manualLock) {
      $("hudExercise").textContent = data.display_name;
    }
    if (state.voiceEnabled && data.form_cue) {
      speakViaSarvam(data.form_cue);
    }
  } catch (err) {
    pushFeed("vision", "VISION ERROR", String(err));
  } finally {
    $("visionBtn").disabled = false;
    $("visionBtn").textContent = "Sarvam Vision Snap";
  }
}

// Hands-free Saaras STT voice command
async function toggleVoiceCommand() {
  const btn = $("micBtn");
  if (state.recorder && state.recorder.state === "recording") {
    state.recorder.stop();
    btn.classList.remove("btn-recording");
    btn.textContent = "Processing...";
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioChunks = [];
    const rec = new MediaRecorder(stream);
    state.recorder = rec;
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) state.audioChunks.push(e.data);
    };
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(state.audioChunks, { type: "audio/webm" });
      const form = new FormData();
      form.append("audio", blob, "command.webm");
      form.append("language_code", "unknown");
      form.append(
        "context_json",
        JSON.stringify({
          active_exercise: engine.activeExercise,
          current_reps: engine.currentReps,
          total_sets: state.sessionSets.length,
          total_calories: state.loggedCalories,
          load_kg: Number($("loadInput").value) || 0,
        })
      );
      try {
        const res = await fetch("/api/sarvam/voice-command", { method: "POST", body: form });
        if (!res.ok) throw new Error(await res.text());
        const data = await res.json();
        pushFeed("voice", `SAARAS STT (${data.detected_language})`, `"${data.transcript}" → ${data.spoken_reply}`);
        applyVoiceAction(data);
        if (state.voiceEnabled && data.spoken_reply) {
          speakViaSarvam(data.spoken_reply);
        }
      } catch (err) {
        pushFeed("voice", "VOICE CMD ERROR", String(err));
      } finally {
        btn.textContent = "Voice Command (Saaras)";
      }
    };
    rec.start();
    btn.classList.add("btn-recording");
    btn.textContent = "Stop & Send";
  } catch (err) {
    pushFeed("voice", "MIC BLOCKED", "Allow microphone access to use Saaras hands-free commands.");
  }
}

function applyVoiceAction(data) {
  if (data.load_kg != null && !Number.isNaN(Number(data.load_kg))) {
    $("loadInput").value = String(data.load_kg);
  }
  if (data.language_code && [...$("langSelect").options].some((o) => o.value === data.language_code)) {
    $("langSelect").value = data.language_code;
  }
  if (data.action === "finish_set") {
    engine.finishCurrentSet("voice_command");
  } else if (data.action === "set_exercise" && data.exercise_key) {
    engine.setManualOverride(data.exercise_key);
    highlightExerciseChip(data.exercise_key);
  } else if (data.action === "vision_check") {
    runVisionSnap();
  }
}

async function openWorkoutSummary() {
  if (engine.currentReps > 0) {
    await persistSetToBackend(engine.finishCurrentSet("session_end"));
  }
  const sid = await ensureSession();
  $("summaryBtn").disabled = true;
  $("summaryBtn").textContent = "Coaching...";
  try {
    const res = await fetch(`/api/sessions/${sid}/summary`, { method: "POST" });
    if (!res.ok) throw new Error(await res.text());
    const { summary, session } = await res.json();
    $("sumHeadline").textContent = summary.headline || "Workout Complete";
    $("sumGrade").textContent = summary.performance_grade || "A";
    $("sumMeta").textContent = `${session.total_sets} sets · ${session.total_reps} reps · ${session.total_calories.toFixed(1)} kcal · ${session.total_volume_kg} kg volume`;

    $("sumHighlights").innerHTML = (summary.highlights || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("");
    $("sumPlan").innerHTML = (summary.next_session_plan || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("");
    $("sumMeal").textContent = summary.recovery_meal_india || "Paneer bhurji + 2 rotis (35g protein)";
    $("sumPlayRecap").onclick = () => speakViaSarvam(summary.voice_recap || summary.headline);

    $("summaryModal").classList.add("open");
    if (state.voiceEnabled && summary.voice_recap) {
      speakViaSarvam(summary.voice_recap);
    }
  } catch (err) {
    pushFeed("system", "COACH ERROR", String(err));
  } finally {
    $("summaryBtn").disabled = false;
    $("summaryBtn").textContent = "Finish & AI Coach";
  }
}

// ---------------- MediaPipe Pose + Render Loop ---------------- //

async function initMediaPipe() {
  if (state.poseLandmarker) return state.poseLandmarker;
  if (state.poseLoading) return null;
  state.poseLoading = true;
  $("stageStatus").textContent = "Loading MediaPipe Pose Landmarker...";
  try {
    const vision = await import("https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs");
    const fileset = await vision.FilesetResolver.forVisionTasks(
      "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
    );
    state.poseLandmarker = await vision.PoseLandmarker.createFromOptions(fileset, {
      baseOptions: {
        modelAssetPath:
          "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
        delegate: "GPU",
      },
      runningMode: "VIDEO",
      numPoses: 1,
    });
    return state.poseLandmarker;
  } catch (err) {
    pushFeed("system", "POSE INIT", "MediaPipe GPU init failed; try Auto-Detect Demo or reload.");
    console.error(err);
    return null;
  } finally {
    state.poseLoading = false;
  }
}

function stopCurrentStream() {
  if (state.rafId) cancelAnimationFrame(state.rafId);
  state.rafId = null;
  if (state.mediaStream) {
    state.mediaStream.getTracks().forEach((t) => t.stop());
    state.mediaStream = null;
  }
  const video = $("videoEl");
  video.pause();
  video.srcObject = null;
  video.removeAttribute("src");
  state.mode = "idle";
}

async function startCamera() {
  stopCurrentStream();
  await ensureSession();
  const landmarker = await initMediaPipe();
  if (!landmarker) return;

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 1280, height: 720, facingMode: "user" },
      audio: false,
    });
    state.mediaStream = stream;
    const video = $("videoEl");
    video.classList.add("mirrored");
    video.srcObject = stream;
    await video.play();

    state.mode = "camera";
    $("stageWrap").classList.remove("is-standby");
    $("stagePlaceholder").classList.add("hidden");
    $("modeBadge").textContent = "LIVE WEBCAM · 30 FPS";
    runVideoPoseLoop();
  } catch (err) {
    pushFeed("system", "CAMERA", "Camera permission denied or unavailable. Use Upload Video or Auto-Detect Demo.");
  }
}

async function handleVideoUpload(file) {
  if (!file) return;
  stopCurrentStream();
  await ensureSession();
  const landmarker = await initMediaPipe();
  if (!landmarker) return;

  const video = $("videoEl");
  video.classList.remove("mirrored");
  video.src = URL.createObjectURL(file);
  video.loop = true;
  await video.play();

  state.mode = "video";
  $("stageWrap").classList.remove("is-standby");
  $("stagePlaceholder").classList.add("hidden");
  $("modeBadge").textContent = `VIDEO · ${file.name.slice(0, 18)}`;
  runVideoPoseLoop();
}

function runVideoPoseLoop() {
  const video = $("videoEl");
  const canvas = $("overlayCanvas");
  const ctx = canvas.getContext("2d");
  let lastVideoTime = -1;

  const tick = () => {
    if (state.mode !== "camera" && state.mode !== "video") return;
    if (video.readyState >= 2 && video.currentTime !== lastVideoTime) {
      lastVideoTime = video.currentTime;
      canvas.width = video.videoWidth || 960;
      canvas.height = video.videoHeight || 600;
      ctx.clearRect(0, 0, canvas.width, canvas.height);

      const now = performance.now();
      const res = state.poseLandmarker.detectForVideo(video, now);
      if (res.landmarks && res.landmarks[0]) {
        const lm = res.landmarks[0];
        drawSkeleton(ctx, lm, canvas.width, canvas.height, state.mode === "camera");
        updateHudFromEngine(engine.processLandmarks(lm, now));
      }
    }
    state.rafId = requestAnimationFrame(tick);
  };
  state.rafId = requestAnimationFrame(tick);
}

async function startDemoMode() {
  stopCurrentStream();
  await ensureSession();
  engine.resetAll();
  engine.setManualOverride(null);

  state.mode = "demo";
  state.demoStartMs = performance.now();
  $("stageWrap").classList.remove("is-standby");
  $("stagePlaceholder").classList.add("hidden");
  $("modeBadge").textContent = "LIVE BIOMECHANICS DEMO";
  pushFeed("system", "DEMO MODE", "Auto-cycling Squats → Bicep Curls → Overhead Press → Push-ups through the live pose classifier.");

  const sequence = ["squats", "bicep_curls", "shoulder_press", "pushups"];
  const secPerExercise = 11;
  const canvas = $("overlayCanvas");
  const ctx = canvas.getContext("2d");

  const tick = () => {
    if (state.mode !== "demo") return;
    const now = performance.now();
    const elapsedSec = (now - state.demoStartMs) / 1000;
    const blockIdx = Math.floor(elapsedSec / secPerExercise) % sequence.length;
    const targetEx = sequence[blockIdx];
    const phaseRad = (elapsedSec % secPerExercise) * 3.1; // ~2 sec per rep

    canvas.width = 960;
    canvas.height = 600;
    ctx.fillStyle = "#06090e";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    drawGridBackground(ctx, canvas.width, canvas.height);

    const lm = generateSyntheticPose(targetEx, phaseRad);
    drawSkeleton(ctx, lm, canvas.width, canvas.height, false);
    updateHudFromEngine(engine.processLandmarks(lm, now));

    state.rafId = requestAnimationFrame(tick);
  };
  state.rafId = requestAnimationFrame(tick);
}

function drawGridBackground(ctx, w, h) {
  ctx.strokeStyle = "rgba(51, 64, 84, 0.25)";
  ctx.lineWidth = 1;
  for (let x = 0; x < w; x += 48) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
    ctx.stroke();
  }
  for (let y = 0; y < h; y += 48) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }
}

function drawSkeleton(ctx, lm, w, h, mirrored) {
  const px = (pt) => ({ x: (mirrored ? 1 - pt.x : pt.x) * w, y: pt.y * h });

  // Head ring
  if (lm[0]) {
    const head = px(lm[0]);
    ctx.beginPath();
    ctx.arc(head.x, head.y, 18, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(200, 255, 0, 0.7)";
    ctx.lineWidth = 2.5;
    ctx.stroke();
  }

  // Bones
  ctx.strokeStyle = "#c8ff00";
  ctx.lineWidth = 3.5;
  ctx.lineCap = "round";
  for (const [i, j] of POSE_CONNECTIONS) {
    const a = px(lm[i]);
    const b = px(lm[j]);
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
  }

  // Joints
  const keyIdx = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28];
  for (const idx of keyIdx) {
    const p = px(lm[idx]);
    ctx.beginPath();
    ctx.arc(p.x, p.y, 5.5, 0, Math.PI * 2);
    ctx.fillStyle = "#080a0d";
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "#c8ff00";
    ctx.stroke();
  }
}

function updateHudFromEngine(frame) {
  if (!frame) return;
  const exMeta = frame.exercise ? EXERCISE_META[frame.exercise] : null;
  $("hudExercise").textContent = exMeta ? exMeta.name : "Scanning movement...";
  $("hudConfidence").textContent = exMeta
    ? `${engine.manualLock ? "LOCKED" : `AUTO · ${Math.round(frame.confidence * 100)}%`} · ${exMeta.joints}`
    : "Move into frame to auto-detect exercise";
  $("hudAngle").textContent = `${frame.primaryAngle}°`;
  $("hudPhase").textContent = frame.phase.toUpperCase();
  $("romVal").textContent = `${frame.romPct}%`;
  $("romFill").style.width = `${frame.romPct}%`;

  // Live calorie burn = logged sets + active ongoing set
  const liveCalc = frame.exercise
    ? estimateCaloriesLocal(
        frame.exercise,
        frame.reps,
        frame.activeDurationSec,
        Number($("weightInput").value) || 72,
        Number($("loadInput").value) || 0,
        state.customMet
      )
    : { calories: 0, effectiveMet: 0 };

  $("kpiReps").textContent = String(frame.reps);
  $("kpiTotalReps").textContent = String(state.loggedReps + frame.reps);
  updateCalorieRing(state.loggedCalories + liveCalc.calories);
  $("kpiMet").textContent = liveCalc.effectiveMet ? `${liveCalc.effectiveMet} MET` : "— MET";

  // Show rest auto-log countdown if user paused mid-set
  if (frame.idleRestSec >= 2.0 && frame.reps > 0) {
    $("restBanner").classList.remove("hidden");
    const remain = Math.max(0, engine.restThresholdSec - frame.idleRestSec);
    $("restCountdown").textContent = `Auto-logging set in ${remain.toFixed(1)}s`;
  } else {
    $("restBanner").classList.add("hidden");
  }
}

// ---------------- UI Rendering ---------------- //

function renderExerciseChips() {
  const container = $("exerciseGrid");
  container.innerHTML = Object.entries(EXERCISE_META)
    .map(
      ([key, meta]) => `
      <div class="ex-chip" data-ex="${key}">
        <div class="ex-chip-name">${meta.name}</div>
        <div class="ex-chip-meta">${meta.met} MET · ${meta.joints}</div>
      </div>`
    )
    .join("");

  container.querySelectorAll(".ex-chip").forEach((el) => {
    el.addEventListener("click", () => {
      const k = el.dataset.ex;
      if (engine.manualLock === k) {
        engine.setManualOverride(null);
        highlightExerciseChip(null);
        pushFeed("system", "AUTO MODE", "Returned to full automatic workout detection.");
      } else {
        engine.setManualOverride(k);
        highlightExerciseChip(k);
        pushFeed("system", "MANUAL LOCK", `Locked detector to ${EXERCISE_META[k].name}. Click again for Auto.`);
      }
    });
  });
}

function highlightExerciseChip(activeKey) {
  document.querySelectorAll(".ex-chip").forEach((el) => {
    el.classList.toggle("active", el.dataset.ex === activeKey);
  });
}

function renderSetsTable() {
  const tbody = $("setsBody");
  if (!state.sessionSets.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">Complete a set (or click Log Set) to record reps & calories.</td></tr>`;
    return;
  }
  tbody.innerHTML = [...state.sessionSets]
    .reverse()
    .map(
      (s) => `
      <tr>
        <td>#${s.set_number}</td>
        <td><strong>${escapeHtml(s.exercise_name)}</strong></td>
        <td>${s.reps}${s.load_kg > 0 ? ` × ${s.load_kg}kg` : ""}</td>
        <td>${Number(s.calories_kcal).toFixed(1)}</td>
        <td>${Math.round(s.avg_rom_pct)}%</td>
      </tr>`
    )
    .join("");
}

function pushFeed(kind, label, msg) {
  const list = $("coachFeed");
  const item = document.createElement("div");
  item.className = `feed-item ${kind}`;
  const ts = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  item.innerHTML = `<div class="feed-meta"><span>${escapeHtml(label)}</span><span>${ts}</span></div><div>${escapeHtml(msg)}</div>`;
  list.prepend(item);
  while (list.children.length > 25) list.lastChild.remove();
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ---------------- Event Wiring ---------------- //

function updateCalorieRing(totalKcal) {
  const goal = Math.max(20, Number($("goalInput").value) || 150);
  const pct = Math.min(100, Math.round((totalKcal / goal) * 100));
  const circumference = 207.35;
  const offset = circumference * (1 - pct / 100);
  $("kpiKcal").textContent = Number(totalKcal).toFixed(1);
  $("goalTargetLabel").textContent = String(goal);
  $("goalPct").textContent = `${pct}%`;
  const ring = $("goalRingFill");
  if (ring) ring.style.strokeDashoffset = String(offset.toFixed(2));
}

async function loadSessionHistory() {
  try {
    const res = await fetch("/api/sessions");
    if (!res.ok) return;
    const { sessions } = await res.json();
    const list = $("historyList");
    $("historyCount").textContent = `${sessions.length} saved`;
    if (!sessions.length) {
      list.innerHTML = `<div class="empty-state">Your persisted workout sessions will appear here.</div>`;
      return;
    }
    list.innerHTML = sessions
      .slice(0, 6)
      .map((s) => {
        const grade = s.ai_summary?.performance_grade ? ` · ${s.ai_summary.performance_grade}` : "";
        return `
          <div class="history-row">
            <span><strong>#${s.id}</strong>${escapeHtml(grade)}</span>
            <span>${s.total_sets} sets · ${s.total_reps} reps</span>
            <span style="color:var(--lime);">${Number(s.total_calories).toFixed(1)} kcal</span>
          </div>`;
      })
      .join("");
  } catch (err) {
    console.warn("History fetch skipped:", err);
  }
}

function boot() {
  renderExerciseChips();
  renderSetsTable();
  updateCalorieRing(0);
  loadSessionHistory();
  $("goalInput").addEventListener("input", () => updateCalorieRing(state.loggedCalories));

  $("cameraBtn").addEventListener("click", startCamera);
  $("demoBtn").addEventListener("click", startDemoMode);
  $("videoInput").addEventListener("change", (e) => handleVideoUpload(e.target.files[0]));
  $("visionBtn").addEventListener("click", runVisionSnap);
  $("micBtn").addEventListener("click", toggleVoiceCommand);
  $("logSetBtn").addEventListener("click", () => {
    if (engine.currentReps > 0) {
      engine.finishCurrentSet("manual_button");
    } else {
      pushFeed("system", "INFO", "Perform at least 1 rep before logging a set.");
    }
  });
  $("prismBtn").addEventListener("click", () => runPrismCheck());
  $("summaryBtn").addEventListener("click", openWorkoutSummary);
  $("closeModalBtn").addEventListener("click", () => $("summaryModal").classList.remove("open"));
  $("voiceToggleBtn").addEventListener("click", () => {
    state.voiceEnabled = !state.voiceEnabled;
    $("voiceToggleBtn").textContent = state.voiceEnabled ? "Voice Spotter: ON" : "Voice Spotter: OFF";
  });
}

boot();
