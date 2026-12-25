/**
 * RepForge AI — Real-Time Biomechanical Auto-Workout Classifier, Rep Counter,
 * Auto-Set Segmenter, Calorie Ticker, and Synthetic Demo Pose Generator.
 *
 * Operates on standard 33-point MediaPipe Pose Landmarks.
 */

export const EXERCISE_META = {
  squats: { name: "Squats", met: 5.5, kcalRep: 0.36, joints: "Hip / Knee" },
  pushups: { name: "Push-ups", met: 8.0, kcalRep: 0.34, joints: "Elbow / Core" },
  bicep_curls: { name: "Bicep Curls", met: 4.0, kcalRep: 0.18, joints: "Elbow" },
  shoulder_press: { name: "Overhead Press", met: 5.0, kcalRep: 0.26, joints: "Shoulder / Elbow" },
  jumping_jacks: { name: "Jumping Jacks", met: 8.2, kcalRep: 0.22, joints: "Full Body" },
  lunges: { name: "Lunges", met: 6.0, kcalRep: 0.38, joints: "Split Knee" },
};

export const POSE_CONNECTIONS = [
  [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
  [11, 23], [12, 24], [23, 24],
  [23, 25], [25, 27], [24, 26], [26, 28],
];

export function calcAngle(a, b, c) {
  const abx = a.x - b.x;
  const aby = a.y - b.y;
  const cbx = c.x - b.x;
  const cby = c.y - b.y;
  const dot = abx * cbx + aby * cby;
  const mag1 = Math.hypot(abx, aby);
  const mag2 = Math.hypot(cbx, cby);
  if (mag1 < 1e-6 || mag2 < 1e-6) return 180;
  const cos = Math.max(-1, Math.min(1, dot / (mag1 * mag2)));
  return (Math.acos(cos) * 180) / Math.PI;
}

export function estimateCaloriesLocal(exerciseKey, reps, durationSec, bodyWeightKg = 72, loadKg = 0, customMet = null) {
  const meta = EXERCISE_META[exerciseKey] || { met: 5.0, kcalRep: 0.28 };
  const baseMet = customMet || meta.met;
  const weight = Math.max(35, Math.min(200, Number(bodyWeightKg) || 72));
  const load = Math.max(0, Math.min(400, Number(loadKg) || 0));
  const effectiveMet = baseMet * (1 + Math.min(0.65, (load / weight) * 0.45));
  const kcalMet = (effectiveMet * 3.5 * weight) / 200 * (Math.max(0, durationSec) / 60);
  const kcalReps = reps * meta.kcalRep * (weight / 70) * (1 + (load / 40) * 0.35);
  const total = reps > 0 ? Math.max(kcalMet, 0.55 * kcalMet + 0.65 * kcalReps) : kcalMet;
  return { calories: Number(total.toFixed(2)), effectiveMet: Number(effectiveMet.toFixed(2)) };
}

export class AutoWorkoutEngine {
  constructor({ onExerciseSwitch, onRepComplete, onSetAutoFinish, restThresholdSec = 8.0 } = {}) {
    this.onExerciseSwitch = onExerciseSwitch || (() => {});
    this.onRepComplete = onRepComplete || (() => {});
    this.onSetAutoFinish = onSetAutoFinish || (() => {});
    this.restThresholdSec = restThresholdSec;

    this.manualLock = null; // null = full auto-detect mode
    this.resetAll();
  }

  resetAll() {
    this.history = [];
    this.voteBuffer = [];
    this.activeExercise = null;
    this.confidence = 0;
    this.phase = "idle"; // 'up' | 'down' | 'idle'
    this.currentReps = 0;
    this.setStartMs = null;
    this.lastRepMs = null;
    this.repDurations = [];
    this.repRoms = [];
    this.peakRomInCurrentRep = 0;
    this.primaryAngle = 180;
    this.lastCompletedSetEndMs = null;
  }

  setManualOverride(exerciseKeyOrNull) {
    this.manualLock = exerciseKeyOrNull || null;
    if (exerciseKeyOrNull && exerciseKeyOrNull !== this.activeExercise) {
      this._switchExercise(exerciseKeyOrNull, 1.0, performance.now());
    }
  }

  _extractFeatures(lm) {
    const ls = lm[11], rs = lm[12];
    const le = lm[13], re = lm[14];
    const lw = lm[15], rw = lm[16];
    const lh = lm[23], rh = lm[24];
    const lk = lm[25], rk = lm[26];
    const la = lm[27], ra = lm[28];

    const shoulderMid = { x: (ls.x + rs.x) / 2, y: (ls.y + rs.y) / 2 };
    const hipMid = { x: (lh.x + rh.x) / 2, y: (lh.y + rh.y) / 2 };
    const dx = Math.abs(shoulderMid.x - hipMid.x);
    const dy = Math.abs(shoulderMid.y - hipMid.y);
    const torsoTiltDeg = (Math.atan2(dx, Math.max(dy, 1e-4)) * 180) / Math.PI;

    const leftElbow = calcAngle(ls, le, lw);
    const rightElbow = calcAngle(rs, re, rw);
    const elbowAngle = (leftElbow + rightElbow) / 2;

    const leftKnee = calcAngle(lh, lk, la);
    const rightKnee = calcAngle(rh, rk, ra);
    const kneeAngle = (leftKnee + rightKnee) / 2;
    const minKnee = Math.min(leftKnee, rightKnee);
    const kneeAsym = Math.abs(leftKnee - rightKnee);

    const shoulderWidth = Math.max(0.05, Math.hypot(ls.x - rs.x, ls.y - rs.y));
    const wristAboveShoulder = ((ls.y - lw.y) + (rs.y - rw.y)) / (2 * shoulderWidth);
    const wristSpread = Math.hypot(lw.x - rw.x, lw.y - rw.y) / shoulderWidth;
    const ankleSpread = Math.hypot(la.x - ra.x, la.y - ra.y) / shoulderWidth;
    const upperArmTilt =
      (Math.abs(le.x - ls.x) + Math.abs(re.x - rs.x)) / (2 * shoulderWidth);

    return {
      torsoTiltDeg,
      elbowAngle,
      kneeAngle,
      minKnee,
      kneeAsym,
      wristAboveShoulder,
      wristSpread,
      ankleSpread,
      upperArmTilt,
      hipY: hipMid.y,
    };
  }

  _classifyWindow() {
    if (this.history.length < 10) return { exercise: null, confidence: 0 };

    const avg = (fn) => this.history.reduce((s, f) => s + fn(f), 0) / this.history.length;
    const range = (fn) => {
      let mn = Infinity, mx = -Infinity;
      for (const f of this.history) {
        const v = fn(f);
        if (v < mn) mn = v;
        if (v > mx) mx = v;
      }
      return mx - mn;
    };
    const maxOf = (fn) => Math.max(...this.history.map(fn));
    const minOf = (fn) => Math.min(...this.history.map(fn));

    const meanTilt = avg((f) => f.torsoTiltDeg);
    const elbowRange = range((f) => f.elbowAngle);
    const kneeRange = range((f) => f.kneeAngle);
    const minKneeRange = range((f) => f.minKnee);
    const wristElevMax = maxOf((f) => f.wristAboveShoulder);
    const wristElevRange = range((f) => f.wristAboveShoulder);
    const ankleSpreadRange = range((f) => f.ankleSpread);
    const wristSpreadRange = range((f) => f.wristSpread);
    const meanAsym = avg((f) => f.kneeAsym);
    const maxAsym = maxOf((f) => f.kneeAsym);
    const minElbow = minOf((f) => f.elbowAngle);
    const minKnee = minOf((f) => f.minKnee);
    const meanUpperArmTilt = avg((f) => f.upperArmTilt);

    const scores = {
      pushups: 0,
      jumping_jacks: 0,
      squats: 0,
      lunges: 0,
      shoulder_press: 0,
      bicep_curls: 0,
    };

    // 1. Push-ups: horizontal torso + elbow flexion
    if (meanTilt > 48) {
      scores.pushups += 0.65 + Math.min(0.35, elbowRange / 75);
    }

    // Standing exercises require upright torso
    if (meanTilt <= 48) {
      // 2. Jumping jacks: overhead arms + wide ankle/wrist spread oscillation
      if (ankleSpreadRange > 0.35 && wristElevRange > 0.65) {
        scores.jumping_jacks += 0.65 + Math.min(0.35, (ankleSpreadRange + wristSpreadRange) / 3.0);
      }

      // 3. Squats vs Lunges: strong knee flexion
      if (minKneeRange > 22 && minKnee < 138) {
        if (meanAsym > 18 || maxAsym > 28) {
          scores.lunges += 0.6 + Math.min(0.38, minKneeRange / 80);
        } else {
          scores.squats += 0.62 + Math.min(0.38, kneeRange / 80);
        }
      }

      // 4. Overhead press: wrists travel clearly above shoulders + elbow extension
      if (wristElevMax > 0.35 && elbowRange > 25 && ankleSpreadRange < 0.32 && kneeRange < 24) {
        scores.shoulder_press += 0.62 + Math.min(0.36, wristElevRange / 1.5);
      }

      // 5. Bicep curls: upright, wrists stay below/near shoulders, elbows bend sharply, knees stable
      if (
        elbowRange > 28 &&
        minElbow < 95 &&
        wristElevMax < 0.35 &&
        kneeRange < 22 &&
        ankleSpreadRange < 0.28 &&
        meanUpperArmTilt < 0.65
      ) {
        scores.bicep_curls += 0.65 + Math.min(0.35, elbowRange / 95);
      }
    }

    let best = null;
    let bestScore = 0;
    for (const [k, v] of Object.entries(scores)) {
      if (v > bestScore) {
        bestScore = v;
        best = k;
      }
    }
    if (bestScore < 0.55) return { exercise: null, confidence: bestScore };
    return { exercise: best, confidence: Math.min(0.99, Number(bestScore.toFixed(2))) };
  }

  _switchExercise(newEx, conf, nowMs) {
    // Auto-close previous set if reps were recorded
    if (this.activeExercise && this.currentReps > 0) {
      this.finishCurrentSet("exercise_switch", nowMs);
    }
    this.activeExercise = newEx;
    this.confidence = conf;
    this.phase = "idle";
    this.currentReps = 0;
    this.setStartMs = nowMs;
    this.lastRepMs = null;
    this.repDurations = [];
    this.repRoms = [];
    this.peakRomInCurrentRep = 0;
    this.onExerciseSwitch(newEx, conf);
  }

  finishCurrentSet(reason = "manual", nowMs = performance.now()) {
    if (!this.activeExercise || this.currentReps <= 0) return null;
    const durationSec = Math.max(
      2.0,
      ((this.lastRepMs || nowMs) - (this.setStartMs || nowMs)) / 1000 + 1.2
    );
    const avgRom = this.repRoms.length
      ? this.repRoms.reduce((a, b) => a + b, 0) / this.repRoms.length
      : 92;
    const avgTempo = this.repDurations.length
      ? this.repDurations.reduce((a, b) => a + b, 0) / this.repDurations.length
      : durationSec / Math.max(1, this.currentReps);
    const romDrop =
      this.repRoms.length >= 4
        ? Math.max(0, this.repRoms[0] - this.repRoms[this.repRoms.length - 1])
        : 0;
    const tempoRatio =
      this.repDurations.length >= 4
        ? this.repDurations[this.repDurations.length - 1] / Math.max(0.4, this.repDurations[0])
        : 1.0;

    const payload = {
      exercise: this.activeExercise,
      reps: this.currentReps,
      duration_sec: Number(durationSec.toFixed(1)),
      avg_rom_pct: Number(avgRom.toFixed(1)),
      rom_drop_pct: Number(romDrop.toFixed(1)),
      avg_tempo_sec: Number(avgTempo.toFixed(2)),
      tempo_slowdown_ratio: Number(tempoRatio.toFixed(2)),
      reason,
      rest_before_set_sec: this.lastCompletedSetEndMs
        ? Math.round((this.setStartMs - this.lastCompletedSetEndMs) / 1000)
        : 60,
    };

    this.currentReps = 0;
    this.setStartMs = null;
    this.lastRepMs = null;
    this.repDurations = [];
    this.repRoms = [];
    this.peakRomInCurrentRep = 0;
    this.lastCompletedSetEndMs = nowMs;

    this.onSetAutoFinish(payload);
    return payload;
  }

  _updateRepState(f, nowMs) {
    const ex = this.activeExercise;
    if (!ex) return;

    let metric = 180;
    let romPct = 0;
    let enterWork = false;
    let finishRep = false;

    if (ex === "squats") {
      metric = f.kneeAngle;
      romPct = Math.max(0, Math.min(100, ((168 - metric) / 78) * 100));
      enterWork = metric < 115;
      finishRep = metric > 156;
    } else if (ex === "lunges") {
      metric = f.minKnee;
      romPct = Math.max(0, Math.min(100, ((165 - metric) / 75) * 100));
      enterWork = metric < 116;
      finishRep = metric > 152;
    } else if (ex === "pushups") {
      metric = f.elbowAngle;
      romPct = Math.max(0, Math.min(100, ((168 - metric) / 78) * 100));
      enterWork = metric < 108;
      finishRep = metric > 150;
    } else if (ex === "bicep_curls") {
      metric = f.elbowAngle;
      romPct = Math.max(0, Math.min(100, ((158 - metric) / 105) * 100));
      enterWork = metric < 72;
      finishRep = metric > 138;
    } else if (ex === "shoulder_press") {
      metric = f.elbowAngle;
      romPct = Math.max(0, Math.min(100, ((metric - 85) / 85) * 100));
      enterWork = metric > 152 && f.wristAboveShoulder > 0.3;
      finishRep = metric < 108;
    } else if (ex === "jumping_jacks") {
      metric = Math.round(f.wristAboveShoulder * 100);
      romPct = Math.max(0, Math.min(100, ((f.wristAboveShoulder + 0.3) / 1.2) * 100));
      enterWork = f.wristAboveShoulder > 0.45 && f.ankleSpread > 0.9;
      finishRep = f.wristAboveShoulder < -0.15;
    }

    this.primaryAngle = Math.round(metric);
    this.peakRomInCurrentRep = Math.max(this.peakRomInCurrentRep, romPct);

    if (enterWork && this.phase !== "down") {
      this.phase = "down";
      if (!this.setStartMs) this.setStartMs = nowMs;
    } else if (finishRep && this.phase === "down") {
      this.phase = "up";
      const minRepGapMs = 420;
      if (!this.lastRepMs || nowMs - this.lastRepMs >= minRepGapMs) {
        if (this.lastRepMs) {
          this.repDurations.push((nowMs - this.lastRepMs) / 1000);
        }
        this.currentReps += 1;
        this.lastRepMs = nowMs;
        this.repRoms.push(Math.max(60, Math.min(100, this.peakRomInCurrentRep || 88)));
        this.peakRomInCurrentRep = 0;

        this.onRepComplete({
          exercise: ex,
          reps: this.currentReps,
          rom_pct: Math.round(this.repRoms[this.repRoms.length - 1]),
          duration_sec: (nowMs - (this.setStartMs || nowMs)) / 1000,
        });
      }
    }

    return romPct;
  }

  processLandmarks(landmarks, nowMs = performance.now()) {
    if (!landmarks || landmarks.length < 29) return null;

    const features = this._extractFeatures(landmarks);
    this.history.push(features);
    if (this.history.length > 45) this.history.shift();

    // Auto-detect workout type unless manually locked
    if (!this.manualLock) {
      const { exercise, confidence } = this._classifyWindow();
      if (exercise) {
        this.voteBuffer.push(exercise);
        if (this.voteBuffer.length > 14) this.voteBuffer.shift();
        const votes = this.voteBuffer.filter((v) => v === exercise).length;
        if (votes >= 9) {
          if (exercise !== this.activeExercise) {
            this._switchExercise(exercise, confidence, nowMs);
          } else {
            this.confidence = confidence;
          }
        }
      }
    }

    const romPct = this._updateRepState(features, nowMs) || 0;

    // Check rest timeout -> auto-close completed set
    let idleRestSec = 0;
    if (this.currentReps > 0 && this.lastRepMs) {
      idleRestSec = (nowMs - this.lastRepMs) / 1000;
      if (idleRestSec >= this.restThresholdSec) {
        this.finishCurrentSet("rest_timeout", nowMs);
        idleRestSec = 0;
      }
    }

    return {
      exercise: this.activeExercise,
      confidence: this.confidence,
      reps: this.currentReps,
      phase: this.phase,
      primaryAngle: this.primaryAngle,
      romPct: Math.round(romPct),
      idleRestSec,
      activeDurationSec: this.setStartMs ? Math.max(0, (nowMs - this.setStartMs) / 1000) : 0,
      features,
    };
  }
}

/**
 * Generates realistic 33-point MediaPipe landmarks for live browser demo mode
 * (automatically cycles Squats -> Bicep Curls -> Overhead Press -> Push-ups).
 */
export function generateSyntheticPose(exerciseKey, phaseRad) {
  const lm = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, z: 0, visibility: 1 }));
  const t = (1 - Math.cos(phaseRad)) / 2; // smooth 0 -> 1 -> 0 rep cycle

  if (exerciseKey === "pushups") {
    // Horizontal side-view push-up skeleton
    const drop = t * 0.14;
    const headY = 0.42 + drop;
    lm[0] = { x: 0.25, y: headY - 0.04, z: 0, visibility: 1 };
    // Shoulders
    lm[11] = { x: 0.34, y: headY, z: 0, visibility: 1 };
    lm[12] = { x: 0.36, y: headY + 0.01, z: 0, visibility: 1 };
    // Wrists planted on floor
    lm[15] = { x: 0.34, y: 0.72, z: 0, visibility: 1 };
    lm[16] = { x: 0.36, y: 0.72, z: 0, visibility: 1 };
    // Elbows bend outward as chest drops
    lm[13] = { x: 0.34 + t * 0.11, y: (headY + 0.72) / 2, z: 0, visibility: 1 };
    lm[14] = { x: 0.36 + t * 0.11, y: (headY + 0.72) / 2, z: 0, visibility: 1 };
    // Hips, knees, ankles in plank line
    lm[23] = { x: 0.56, y: 0.50 + drop * 0.6, z: 0, visibility: 1 };
    lm[24] = { x: 0.58, y: 0.51 + drop * 0.6, z: 0, visibility: 1 };
    lm[25] = { x: 0.71, y: 0.59 + drop * 0.3, z: 0, visibility: 1 };
    lm[26] = { x: 0.72, y: 0.60 + drop * 0.3, z: 0, visibility: 1 };
    lm[27] = { x: 0.84, y: 0.71, z: 0, visibility: 1 };
    lm[28] = { x: 0.85, y: 0.71, z: 0, visibility: 1 };
    return lm;
  }

  // Upright base coordinates
  const hipDrop = exerciseKey === "squats" ? t * 0.17 : exerciseKey === "lunges" ? t * 0.14 : 0;
  const shY = 0.27 + hipDrop;
  const hipY = 0.52 + hipDrop;

  lm[0] = { x: 0.5, y: shY - 0.09, z: 0, visibility: 1 };
  lm[11] = { x: 0.42, y: shY, z: 0, visibility: 1 };
  lm[12] = { x: 0.58, y: shY, z: 0, visibility: 1 };
  lm[23] = { x: 0.44, y: hipY, z: 0, visibility: 1 };
  lm[24] = { x: 0.56, y: hipY, z: 0, visibility: 1 };

  if (exerciseKey === "squats") {
    lm[13] = { x: 0.38, y: shY + 0.11, z: 0, visibility: 1 };
    lm[14] = { x: 0.62, y: shY + 0.11, z: 0, visibility: 1 };
    lm[15] = { x: 0.41, y: shY + 0.08, z: 0, visibility: 1 };
    lm[16] = { x: 0.59, y: shY + 0.08, z: 0, visibility: 1 };
    // Standing knees straight at t=0 (~177 deg), flexing deep at t=1 (~78 deg)
    lm[25] = { x: 0.43 - t * 0.13, y: 0.71 + t * 0.02, z: 0, visibility: 1 };
    lm[26] = { x: 0.57 + t * 0.13, y: 0.71 + t * 0.02, z: 0, visibility: 1 };
    lm[27] = { x: 0.43, y: 0.89, z: 0, visibility: 1 };
    lm[28] = { x: 0.57, y: 0.89, z: 0, visibility: 1 };
  } else if (exerciseKey === "bicep_curls") {
    // Upper arms pinned vertically; forearms curl from extended (165 deg) to curled (42 deg)
    lm[13] = { x: 0.40, y: shY + 0.16, z: 0, visibility: 1 };
    lm[14] = { x: 0.60, y: shY + 0.16, z: 0, visibility: 1 };
    const rad = (165 - t * 125) * (Math.PI / 180);
    const fLen = 0.15;
    lm[15] = { x: lm[13].x - Math.sin(rad) * fLen * 0.4, y: lm[13].y - Math.cos(rad) * fLen, z: 0, visibility: 1 };
    lm[16] = { x: lm[14].x + Math.sin(rad) * fLen * 0.4, y: lm[14].y - Math.cos(rad) * fLen, z: 0, visibility: 1 };
    lm[25] = { x: 0.44, y: 0.71, z: 0, visibility: 1 };
    lm[26] = { x: 0.56, y: 0.71, z: 0, visibility: 1 };
    lm[27] = { x: 0.44, y: 0.89, z: 0, visibility: 1 };
    lm[28] = { x: 0.56, y: 0.89, z: 0, visibility: 1 };
  } else if (exerciseKey === "shoulder_press") {
    // Elbows & wrists press from ear rack up overhead
    lm[13] = { x: 0.34 + t * 0.06, y: shY + 0.03 - t * 0.13, z: 0, visibility: 1 };
    lm[14] = { x: 0.66 - t * 0.06, y: shY + 0.03 - t * 0.13, z: 0, visibility: 1 };
    lm[15] = { x: 0.37 + t * 0.04, y: shY - 0.07 - t * 0.19, z: 0, visibility: 1 };
    lm[16] = { x: 0.63 - t * 0.04, y: shY - 0.07 - t * 0.19, z: 0, visibility: 1 };
    lm[25] = { x: 0.44, y: 0.71, z: 0, visibility: 1 };
    lm[26] = { x: 0.56, y: 0.71, z: 0, visibility: 1 };
    lm[27] = { x: 0.44, y: 0.89, z: 0, visibility: 1 };
    lm[28] = { x: 0.56, y: 0.89, z: 0, visibility: 1 };
  } else if (exerciseKey === "jumping_jacks") {
    const armAngle = -Math.PI / 2 + t * Math.PI * 0.92;
    lm[13] = { x: lm[11].x - Math.cos(armAngle) * 0.11, y: lm[11].y - Math.sin(armAngle) * 0.11, z: 0, visibility: 1 };
    lm[14] = { x: lm[12].x + Math.cos(armAngle) * 0.11, y: lm[12].y - Math.sin(armAngle) * 0.11, z: 0, visibility: 1 };
    lm[15] = { x: lm[11].x - Math.cos(armAngle) * 0.22, y: lm[11].y - Math.sin(armAngle) * 0.22, z: 0, visibility: 1 };
    lm[16] = { x: lm[12].x + Math.cos(armAngle) * 0.22, y: lm[12].y - Math.sin(armAngle) * 0.22, z: 0, visibility: 1 };
    const spread = 0.03 + t * 0.14;
    lm[25] = { x: 0.46 - spread * 0.5, y: 0.71, z: 0, visibility: 1 };
    lm[26] = { x: 0.54 + spread * 0.5, y: 0.71, z: 0, visibility: 1 };
    lm[27] = { x: 0.47 - spread, y: 0.89, z: 0, visibility: 1 };
    lm[28] = { x: 0.53 + spread, y: 0.89, z: 0, visibility: 1 };
  } else {
    // Lunges (asymmetric knee flexion)
    lm[13] = { x: 0.39, y: shY + 0.14, z: 0, visibility: 1 };
    lm[14] = { x: 0.61, y: shY + 0.14, z: 0, visibility: 1 };
    lm[15] = { x: 0.41, y: shY + 0.24, z: 0, visibility: 1 };
    lm[16] = { x: 0.59, y: shY + 0.24, z: 0, visibility: 1 };
    lm[25] = { x: 0.36 - t * 0.07, y: 0.70, z: 0, visibility: 1 };
    lm[26] = { x: 0.58, y: 0.72 + t * 0.10, z: 0, visibility: 1 };
    lm[27] = { x: 0.36, y: 0.89, z: 0, visibility: 1 };
    lm[28] = { x: 0.65, y: 0.89, z: 0, visibility: 1 };
  }

  return lm;
}
