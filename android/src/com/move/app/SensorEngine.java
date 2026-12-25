package com.move.app;

import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;

/**
 * Pure 50 Hz Wrist IMU (3-Axis Accelerometer + Gyroscope) & Biomarker (PPG Heart Rate / HRV)
 * Workout Auto-Classifier, Rep Counter, VBT Velocity-Loss Tracker, and Keytel Calorie Engine.
 *
 * Zero camera dependency.
 */
public class SensorEngine implements SensorEventListener {

    public interface Listener {
        void onWorkoutDetected(String workoutKey, String displayName, float confidence);
        void onRepCompleted(String workoutKey, int repCount, float velocityLossPct, float hrBpm, float totalKcal);
        void onSetCompleted(SetSummary setSummary);
        void onFrameUpdated(LiveState state);
    }

    public static class SetSummary {
        public String workoutKey;
        public String workoutName;
        public int reps;
        public float durationSec;
        public float avgHrBpm;
        public float peakHrBpm;
        public float hrvMs;
        public float velocityLossPct;
        public float gyroStability;
        public float caloriesKcal;
        public float loadKg;
        public String sensorSource;
    }

    public static class LiveState {
        public String workoutKey = "idle";
        public String workoutName = "READY TO MOVE";
        public float confidence = 0f;
        public int currentReps = 0;
        public int totalSets = 0;
        public int totalReps = 0;
        public float hrBpm = 76f;
        public int hrZone = 1;
        public float hrvMs = 64f;
        public float velocityLossPct = 0f;
        public float gyroStability = 96f;
        public float totalCalories = 0f;
        public float calorieGoal = 150f;
        public float loadKg = 0f;
        public float[] waveSamples = new float[64];
        public boolean isRunning = false;
        public boolean isHardwareSensor = false;
        public float restCountdownSec = 0f;
    }

    private static final int WINDOW = 96; // ~2s at 50 Hz
    private final float[] axBuf = new float[WINDOW];
    private final float[] ayBuf = new float[WINDOW];
    private final float[] azBuf = new float[WINDOW];
    private final float[] gxBuf = new float[WINDOW];
    private final float[] gyBuf = new float[WINDOW];
    private final float[] gzBuf = new float[WINDOW];
    private final float[] waveBuf = new float[64];
    private int bufIdx = 0;
    private int bufCount = 0;
    private int waveIdx = 0;

    private float lastAx = 0f, lastAy = 9.81f, lastAz = 0f;
    private float lastGx = 0f, lastGy = 0f, lastGz = 0f;
    private float gravityX = 0f, gravityY = 9.81f, gravityZ = 0f;

    private final LiveState state = new LiveState();
    private final Listener listener;

    private float bodyWeightKg = 72f;
    private int age = 26;

    // Rep state machine
    private boolean inPeak = false;
    private float currentRepPeak = 0f;
    private float baselineRepPeak = 0f;
    private long setStartMs = 0L;
    private long lastRepMs = 0L;
    private long lastSampleMs = 0L;

    // Set biomarker accumulators
    private float setHrSum = 0f;
    private int setHrSamples = 0;
    private float setPeakHr = 0f;
    private float setCalories = 0f;

    // Classifier hysteresis
    private String candidateKey = null;
    private int candidateVotes = 0;
    private int samplesSinceClassify = 0;

    public SensorEngine(Listener listener) {
        this.listener = listener;
    }

    public LiveState getState() {
        return state;
    }

    public void setLoadKg(float kg) {
        state.loadKg = Math.max(0f, kg);
        notifyFrame();
    }

    public void setRunning(boolean running, boolean hardware) {
        state.isRunning = running;
        state.isHardwareSensor = hardware;
        if (!running && state.currentReps > 0) {
            closeCurrentSet(System.currentTimeMillis());
        }
        notifyFrame();
    }

    public void resetSession() {
        bufCount = 0;
        bufIdx = 0;
        state.workoutKey = "idle";
        state.workoutName = "READY TO MOVE";
        state.confidence = 0f;
        state.currentReps = 0;
        state.totalSets = 0;
        state.totalReps = 0;
        state.totalCalories = 0f;
        state.velocityLossPct = 0f;
        state.restCountdownSec = 0f;
        baselineRepPeak = 0f;
        setStartMs = 0L;
        lastRepMs = 0L;
        candidateKey = null;
        candidateVotes = 0;
        notifyFrame();
    }

    @Override
    public void onSensorChanged(SensorEvent event) {
        if (!state.isRunning || !state.isHardwareSensor) return;
        int type = event.sensor.getType();
        if (type == Sensor.TYPE_ACCELEROMETER) {
            lastAx = event.values[0];
            lastAy = event.values[1];
            lastAz = event.values[2];
            ingestSample(lastAx, lastAy, lastAz, lastGx, lastGy, lastGz, state.hrBpm, state.hrvMs, System.currentTimeMillis());
        } else if (type == Sensor.TYPE_GYROSCOPE) {
            lastGx = event.values[0];
            lastGy = event.values[1];
            lastGz = event.values[2];
        } else if (type == Sensor.TYPE_HEART_RATE && event.values.length > 0 && event.values[0] > 35f) {
            state.hrBpm = event.values[0];
            state.hrZone = computeHrZone(state.hrBpm, age);
        }
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {}

    /**
     * Unified 50 Hz ingestion entry point used by BOTH real hardware SensorManager
     * and the Live Wrist IMU Demo stream.
     */
    public void ingestSample(
        float ax, float ay, float az,
        float gx, float gy, float gz,
        float hrBpm, float hrvMs, long nowMs
    ) {
        if (!state.isRunning) return;

        // Low-pass gravity filter
        float alpha = 0.86f;
        gravityX = alpha * gravityX + (1f - alpha) * ax;
        gravityY = alpha * gravityY + (1f - alpha) * ay;
        gravityZ = alpha * gravityZ + (1f - alpha) * az;

        float lax = ax - gravityX;
        float lay = ay - gravityY;
        float laz = az - gravityZ;

        axBuf[bufIdx] = lax;
        ayBuf[bufIdx] = lay;
        azBuf[bufIdx] = laz;
        gxBuf[bufIdx] = gx;
        gyBuf[bufIdx] = gy;
        gzBuf[bufIdx] = gz;
        bufIdx = (bufIdx + 1) % WINDOW;
        if (bufCount < WINDOW) bufCount++;

        float linMag = (float) Math.sqrt(lax * lax + lay * lay + laz * laz);
        float signedSignal = lay * 0.9f + laz * 0.7f + gx * 0.95f + gz * 0.6f;
        waveBuf[waveIdx] = Math.max(-1f, Math.min(1f, signedSignal / 4.2f));
        waveIdx = (waveIdx + 1) % waveBuf.length;
        for (int i = 0; i < waveBuf.length; i++) {
            state.waveSamples[i] = waveBuf[(waveIdx + i) % waveBuf.length];
        }

        state.hrBpm = hrBpm;
        state.hrvMs = hrvMs;
        state.hrZone = computeHrZone(hrBpm, age);

        // Integrate Keytel clinical heart-rate calories continuously
        if (lastSampleMs > 0 && nowMs > lastSampleMs) {
            float dtSec = Math.min(0.2f, (nowMs - lastSampleMs) / 1000f);
            float kcalPerMin = Math.max(1.5f, (-55.0969f + 0.6309f * hrBpm + 0.1988f * bodyWeightKg + 0.2017f * age) / 4.184f);
            float inc = kcalPerMin * (dtSec / 60f);
            if (!"idle".equals(state.workoutKey)) {
                state.totalCalories += inc;
                setCalories += inc;
                setHrSum += hrBpm;
                setHrSamples++;
                if (hrBpm > setPeakHr) setPeakHr = hrBpm;
            }
        }
        lastSampleMs = nowMs;

        // Classify workout every 10 samples (~200 ms)
        samplesSinceClassify++;
        if (bufCount >= 40 && samplesSinceClassify >= 10) {
            samplesSinceClassify = 0;
            classifyWindow(nowMs);
        }

        // Rep counting & VBT velocity loss on active workout
        if (!"idle".equals(state.workoutKey)) {
            updateRepDetector(lax, lay, laz, gx, gy, gz, linMag, nowMs);
        }

        // Auto-set close on 6.5s stillness
        if (state.currentReps > 0 && lastRepMs > 0) {
            float idleSec = (nowMs - lastRepMs) / 1000f;
            if (idleSec >= 2.5f) {
                state.restCountdownSec = Math.max(0f, 6.5f - idleSec);
            } else {
                state.restCountdownSec = 0f;
            }
            if (idleSec >= 6.5f) {
                closeCurrentSet(nowMs);
            }
        } else {
            state.restCountdownSec = 0f;
        }

        notifyFrame();
    }

    private void classifyWindow(long nowMs) {
        float ex = 0f, ey = 0f, ez = 0f;
        float gPeak = 0f, gzPeak = 0f, aPeak = 0f;
        int zeroCross = 0;
        float prevY = ayBuf[0];

        for (int i = 0; i < bufCount; i++) {
            float ax = axBuf[i], ay = ayBuf[i], az = azBuf[i];
            ex += ax * ax;
            ey += ay * ay;
            ez += az * az;
            float am = (float) Math.sqrt(ax * ax + ay * ay + az * az);
            if (am > aPeak) aPeak = am;

            float gm = (float) Math.sqrt(gxBuf[i] * gxBuf[i] + gyBuf[i] * gyBuf[i] + gzBuf[i] * gzBuf[i]);
            if (gm > gPeak) gPeak = gm;
            if (Math.abs(gzBuf[i]) > gzPeak) gzPeak = Math.abs(gzBuf[i]);

            if ((prevY < 0 && ay >= 0) || (prevY >= 0 && ay < 0)) zeroCross++;
            prevY = ay;
        }

        float totalE = ex + ey + ez + 1e-4f;
        float rx = ex / totalE;
        float ry = ey / totalE;
        float rz = ez / totalE;
        float rmsAcc = (float) Math.sqrt(totalE / bufCount);
        float estFreqHz = (zeroCross / 2f) / Math.max(0.5f, bufCount / 50f);

        if (rmsAcc < 0.75f && gPeak < 0.8f) {
            return; // resting stillness
        }

        String detected;
        float conf;

        if (estFreqHz > 1.55f && aPeak > 9.5f) {
            detected = "hiit_cardio";
            conf = 0.94f;
        } else if (gzPeak > 2.3f && rx > 0.36f) {
            detected = "lateral_raises";
            conf = 0.91f;
        } else if (gPeak > 2.6f && ry > 0.35f) {
            detected = "bicep_curls";
            conf = 0.95f;
        } else if (rz > 0.50f && gPeak < 2.2f) {
            detected = "bench_pushup";
            conf = 0.92f;
        } else if (ry > 0.55f && aPeak > 4.2f && gPeak < 2.0f) {
            detected = "overhead_press";
            conf = 0.93f;
        } else {
            detected = "squats";
            conf = 0.90f;
        }

        // Hysteresis voting (3 consecutive windows = ~0.6s clean switch)
        if (detected.equals(candidateKey)) {
            candidateVotes++;
        } else {
            candidateKey = detected;
            candidateVotes = 1;
        }

        if (candidateVotes >= 3 && !detected.equals(state.workoutKey)) {
            if (state.currentReps > 0) {
                closeCurrentSet(nowMs);
            }
            state.workoutKey = detected;
            state.workoutName = displayNameFor(detected);
            state.confidence = conf;
            setStartMs = nowMs;
            baselineRepPeak = 0f;
            inPeak = false;
            currentRepPeak = 0f;
            state.velocityLossPct = 0f;
            if (listener != null) {
                listener.onWorkoutDetected(detected, state.workoutName, conf);
            }
        } else if (detected.equals(state.workoutKey)) {
            state.confidence = conf;
        }
    }

    private void updateRepDetector(
        float lax, float lay, float laz,
        float gx, float gy, float gz,
        float linMag, long nowMs
    ) {
        float primary;
        float highThresh;
        float lowThresh;

        switch (state.workoutKey) {
            case "bicep_curls":
                primary = Math.abs(gx) + 0.25f * Math.abs(lay);
                highThresh = 2.1f;
                lowThresh = 0.85f;
                break;
            case "lateral_raises":
                primary = Math.abs(gz) + 0.25f * Math.abs(lax);
                highThresh = 1.9f;
                lowThresh = 0.75f;
                break;
            case "bench_pushup":
                primary = Math.abs(laz);
                highThresh = 2.4f;
                lowThresh = 0.85f;
                break;
            case "hiit_cardio":
                primary = linMag;
                highThresh = 5.5f;
                lowThresh = 2.0f;
                break;
            default: // overhead_press, squats
                primary = Math.abs(lay);
                highThresh = 2.2f;
                lowThresh = 0.85f;
                break;
        }

        if (primary > highThresh) {
            inPeak = true;
            if (primary > currentRepPeak) currentRepPeak = primary;
        } else if (inPeak && primary < lowThresh) {
            inPeak = false;
            long minGap = "hiit_cardio".equals(state.workoutKey) ? 340L : 850L;
            if (lastRepMs == 0 || (nowMs - lastRepMs) >= minGap) {
                if (setStartMs == 0) setStartMs = nowMs;
                state.currentReps++;
                state.totalReps++;
                lastRepMs = nowMs;

                // Track VBT Concentric Velocity Loss %
                if (baselineRepPeak <= 0f) {
                    baselineRepPeak = Math.max(1f, currentRepPeak);
                } else {
                    float drop = Math.max(0f, (baselineRepPeak - currentRepPeak) / baselineRepPeak * 100f);
                    state.velocityLossPct = Math.min(45f, 0.4f * state.velocityLossPct + 0.6f * drop);
                }

                // Gyro stability score (penalize unintended lateral jitter)
                float jitter = Math.abs(gx) * 0.25f + Math.abs(gz) * 0.25f;
                state.gyroStability = Math.max(62f, Math.min(99f, 96f - jitter * 2.2f - state.velocityLossPct * 0.35f));

                // Add anaerobic mechanical work bonus per rep
                float repBonus = (0.28f + (state.loadKg / 40f) * 0.14f) * (bodyWeightKg / 70f);
                state.totalCalories += repBonus;
                setCalories += repBonus;
                currentRepPeak = 0f;

                if (listener != null) {
                    listener.onRepCompleted(
                        state.workoutKey,
                        state.currentReps,
                        state.velocityLossPct,
                        state.hrBpm,
                        state.totalCalories
                    );
                }
            }
        }
    }

    public void closeCurrentSet(long nowMs) {
        if (state.currentReps <= 0 || "idle".equals(state.workoutKey)) return;
        SetSummary s = new SetSummary();
        s.workoutKey = state.workoutKey;
        s.workoutName = state.workoutName;
        s.reps = state.currentReps;
        s.durationSec = Math.max(3f, (nowMs - (setStartMs > 0 ? setStartMs : nowMs)) / 1000f);
        s.avgHrBpm = setHrSamples > 0 ? (setHrSum / setHrSamples) : state.hrBpm;
        s.peakHrBpm = Math.max(setPeakHr, state.hrBpm);
        s.hrvMs = state.hrvMs;
        s.velocityLossPct = state.velocityLossPct;
        s.gyroStability = state.gyroStability;
        s.caloriesKcal = setCalories;
        s.loadKg = state.loadKg;
        s.sensorSource = state.isHardwareSensor ? "watch_hardware_imu" : "watch_imu_stream";

        state.totalSets++;
        state.currentReps = 0;
        state.restCountdownSec = 0f;
        setStartMs = 0L;
        lastRepMs = 0L;
        setHrSum = 0f;
        setHrSamples = 0;
        setPeakHr = 0f;
        setCalories = 0f;
        baselineRepPeak = 0f;

        if (listener != null) {
            listener.onSetCompleted(s);
        }
        notifyFrame();
    }

    private void notifyFrame() {
        if (listener != null) listener.onFrameUpdated(state);
    }

    public static int computeHrZone(float hr, int age) {
        float maxHr = Math.max(140f, 208f - 0.7f * age);
        float pct = (hr / maxHr) * 100f;
        if (pct < 60f) return 1;
        if (pct < 70f) return 2;
        if (pct < 80f) return 3;
        if (pct < 90f) return 4;
        return 5;
    }

    public static String displayNameFor(String key) {
        switch (key) {
            case "bicep_curls": return "BICEP CURLS";
            case "overhead_press": return "OVERHEAD PRESS";
            case "bench_pushup": return "BENCH / PUSH-UP";
            case "squats": return "SQUATS";
            case "lateral_raises": return "LATERAL RAISES";
            case "hiit_cardio": return "HIIT / SPRINT";
            default: return "READY TO MOVE";
        }
    }
}
