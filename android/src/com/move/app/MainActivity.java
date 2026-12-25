package com.move.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.Sensor;
import android.hardware.SensorManager;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Base64;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.FrameLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;

/**
 * Move — Native Wear OS / Samsung Galaxy Watch & Android Sensor App.
 * Zero camera. Pure 50 Hz IMU (Accel + Gyro) + PPG Heart Rate/HRV + Sarvam AI.
 */
public class MainActivity extends Activity implements SensorEngine.Listener, WatchDialView.ActionListener {

    private static final String BACKEND_URL = "http://10.0.2.2:8000";
    private static final int REQ_PERMS = 2001;

    private SensorManager sensorManager;
    private Sensor accelSensor, gyroSensor, hrSensor;
    private SensorEngine engine;
    private WatchDialView dialView;
    private SarvamApiClient api;
    private Vibrator vibrator;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private int sessionId = -1;
    private boolean demoStreamActive = false;
    private long demoStartMs = 0L;
    private int lastPrismRepMark = 0;

    private final String[] langCodes = { "en-IN", "hi-IN", "ta-IN" };
    private final String[] langLabels = { "EN", "HI", "TA" };
    private int langIdx = 0;
    private final float[] loadSteps = { 0f, 10f, 15f, 20f, 30f };
    private int loadIdx = 2; // default 15 kg

    private MediaRecorder recorder;
    private File recFile;
    private boolean isRecording = false;
    private MediaPlayer audioPlayer;

    // 50 Hz Wrist IMU + Biomarker Streamer (runs on emulator when wrist isn't physically moving)
    private final Runnable imuStreamTick = new Runnable() {
        private final String[] seq = { "bicep_curls", "overhead_press", "bench_pushup", "squats", "hiit_cardio" };

        @Override
        public void run() {
            if (!demoStreamActive) return;
            long now = System.currentTimeMillis();
            float elapsed = (now - demoStartMs) / 1000f;
            int idx = ((int) (elapsed / 14f)) % seq.length;
            String ex = seq[idx];
            float localT = elapsed % 14f;

            // Simulate natural HR climb + HRV drop across workout intensity
            float baseHr = ex.equals("hiit_cardio") ? 158f : ex.equals("squats") ? 142f : 124f;
            float hr = baseHr + Math.min(18f, elapsed * 0.25f) + (float) (Math.sin(elapsed * 0.7) * 3.0);
            float hrv = Math.max(28f, 64f - (hr - 110f) * 0.52f);

            // Simulate realistic VBT fatigue decay on concentric peak over the set
            float fatigueFactor = Math.max(0.72f, 1.0f - (localT / 14f) * 0.24f);
            float w = ex.equals("hiit_cardio") ? 12.5f : 3.2f; // rad/s rep cadence
            float s = (float) Math.sin(localT * w);
            float c = (float) Math.cos(localT * w);

            float ax = 0.2f, ay = 9.81f, az = 0.2f;
            float gx = 0.1f, gy = 0.1f, gz = 0.1f;

            if (ex.equals("bicep_curls")) {
                ay = 9.81f + 3.2f * s * fatigueFactor;
                az = 1.1f * c;
                gx = 3.6f * s * fatigueFactor;
                gy = 1.2f * c;
            } else if (ex.equals("overhead_press")) {
                ay = 9.81f + 5.6f * s * fatigueFactor;
                ax = 0.6f * c;
                gx = 0.7f * s;
            } else if (ex.equals("bench_pushup")) {
                az = 4.6f * s * fatigueFactor;
                ax = 1.2f * c;
                ay = 9.81f + 0.8f * s;
                gx = 0.6f * s;
            } else if (ex.equals("squats")) {
                ay = 9.81f + 3.8f * (float) Math.sin(localT * 2.7f) * fatigueFactor;
                az = 1.1f * (float) Math.cos(localT * 2.7f);
                gx = 0.5f * s;
            } else { // hiit_cardio
                ay = 9.81f + 10.5f * s * fatigueFactor;
                ax = 4.5f * c;
                az = 3.8f * s;
                gx = 2.1f * c;
            }

            engine.ingestSample(ax, ay, az, gx, gy, gz, hr, hrv, now);
            mainHandler.postDelayed(this, 20); // 50 Hz
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().setStatusBarColor(Color.BLACK);
        getWindow().setNavigationBarColor(Color.BLACK);

        vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
        sensorManager = (SensorManager) getSystemService(Context.SENSOR_SERVICE);
        if (sensorManager != null) {
            accelSensor = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
            gyroSensor = sensorManager.getDefaultSensor(Sensor.TYPE_GYROSCOPE);
            hrSensor = sensorManager.getDefaultSensor(Sensor.TYPE_HEART_RATE);
        }

        api = new SarvamApiClient(BACKEND_URL);
        engine = new SensorEngine(this);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
        }

        dialView = new WatchDialView(this, this);
        dialView.setLangLabel(langLabels[langIdx]);
        engine.setLoadKg(loadSteps[loadIdx]);
        dialView.updateState(engine.getState());
        root.addView(dialView);
        setContentView(root);

        requestPermsIfNeeded();
    }

    private void requestPermsIfNeeded() {
        if (checkSelfPermission(Manifest.permission.BODY_SENSORS) != PackageManager.PERMISSION_GRANTED
            || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(
                new String[] { Manifest.permission.BODY_SENSORS, Manifest.permission.RECORD_AUDIO },
                REQ_PERMS
            );
        }
    }

    private void buzz(long ms) {
        try {
            if (vibrator != null && vibrator.hasVibrator()) {
                vibrator.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE));
            }
        } catch (Exception ignored) {}
    }

    private void ensureBackendSession() {
        if (sessionId > 0) return;
        try {
            JSONObject body = new JSONObject();
            body.put("body_weight_kg", 72.0);
            body.put("age", 26);
            body.put("language_code", langCodes[langIdx]);
            body.put("device_model", Build.MODEL + " (Wear OS / Move)");
            api.postJson("/api/sessions", body, new SarvamApiClient.JsonCallback() {
                @Override public void onSuccess(JSONObject json) {
                    sessionId = json.optInt("id", -1);
                }
                @Override public void onError(String message) {}
            });
        } catch (Exception ignored) {}
    }

    // ---------------- WatchDialView Actions ----------------

    @Override
    public void onToggleWorkout() {
        buzz(35);
        if (!engine.getState().isRunning) {
            ensureBackendSession();
            // Start live wrist IMU stream (on real watches, set hardware=true to use physical SensorManager)
            boolean isEmulator = Build.FINGERPRINT.contains("generic") || Build.MODEL.contains("Emulator") || Build.MODEL.contains("sdk");
            if (isEmulator) {
                demoStreamActive = true;
                demoStartMs = System.currentTimeMillis();
                engine.setRunning(true, false);
                mainHandler.post(imuStreamTick);
            } else {
                engine.setRunning(true, true);
                if (accelSensor != null) sensorManager.registerListener(engine, accelSensor, SensorManager.SENSOR_DELAY_GAME);
                if (gyroSensor != null) sensorManager.registerListener(engine, gyroSensor, SensorManager.SENSOR_DELAY_GAME);
                if (hrSensor != null) sensorManager.registerListener(engine, hrSensor, SensorManager.SENSOR_DELAY_NORMAL);
            }
        } else {
            demoStreamActive = false;
            mainHandler.removeCallbacks(imuStreamTick);
            if (sensorManager != null) sensorManager.unregisterListener(engine);
            engine.setRunning(false, false);
        }
    }

    @Override
    public void onMicTap() {
        buzz(30);
        if (!isRecording) {
            startVoiceRecord();
        } else {
            stopAndSendVoiceCommand();
        }
    }

    @Override
    public void onCoachTap() {
        buzz(40);
        if (engine.getState().currentReps > 0) {
            engine.closeCurrentSet(System.currentTimeMillis());
        }
        if (sessionId <= 0) {
            dialView.showCoachBanner("Start a workout first!", 2500);
            return;
        }
        dialView.showCoachBanner("Sarvam 105B analyzing biomarkers…", 5000);
        api.postJson("/api/sessions/" + sessionId + "/summary", new JSONObject(), new SarvamApiClient.JsonCallback() {
            @Override
            public void onSuccess(JSONObject json) {
                JSONObject sum = json.optJSONObject("summary");
                if (sum == null) return;
                String headline = sum.optString("headline", "Workout Complete");
                String grade = sum.optString("performance_grade", "A");
                int recoveryH = sum.optInt("cns_recovery_hours", 24);
                String meal = sum.optString("recovery_meal_india", "");
                String voice = sum.optString("voice_recap", headline);

                StringBuilder msg = new StringBuilder();
                msg.append("Grade: ").append(grade).append("  |  CNS Recovery: ").append(recoveryH).append("h\n\n");
                JSONArray hl = sum.optJSONArray("highlights");
                if (hl != null) {
                    for (int i = 0; i < hl.length(); i++) {
                        msg.append("• ").append(hl.optString(i)).append("\n");
                    }
                }
                if (!meal.isEmpty()) {
                    msg.append("\nRecovery Meal:\n").append(meal);
                }

                runOnUiThread(() -> {
                    new AlertDialog.Builder(MainActivity.this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                        .setTitle(headline)
                        .setMessage(msg.toString())
                        .setPositiveButton("Done", null)
                        .show();
                });
                speakViaBulbul(voice);
            }

            @Override
            public void onError(String message) {
                runOnUiThread(() -> dialView.showCoachBanner("Coach offline", 3000));
            }
        });
    }

    @Override
    public void onCycleLoad() {
        loadIdx = (loadIdx + 1) % loadSteps.length;
        engine.setLoadKg(loadSteps[loadIdx]);
        buzz(20);
    }

    @Override
    public void onCycleLang() {
        langIdx = (langIdx + 1) % langCodes.length;
        dialView.setLangLabel(langLabels[langIdx]);
        buzz(20);
    }

    // ---------------- SensorEngine Callbacks ----------------

    @Override
    public void onWorkoutDetected(String workoutKey, String displayName, float confidence) {
        buzz(60);
        runOnUiThread(() -> dialView.showCoachBanner("Detected " + displayName, 2500));
        String cue = langCodes[langIdx].equals("hi-IN")
            ? displayName + " शुरू। रिदम बनाए रखें।"
            : "Detected " + displayName.toLowerCase() + ".";
        speakViaBulbul(cue);
    }

    @Override
    public void onRepCompleted(String workoutKey, int repCount, float velocityLossPct, float hrBpm, float totalKcal) {
        buzz(18);
        runOnUiThread(() -> dialView.triggerRepPop());
        if (repCount >= 4 && repCount % 4 == 0 && repCount != lastPrismRepMark) {
            lastPrismRepMark = repCount;
            triggerSarvamPrismCheck();
        }
    }

    @Override
    public void onSetCompleted(SensorEngine.SetSummary s) {
        lastPrismRepMark = 0;
        buzz(80);
        if (sessionId > 0) {
            try {
                JSONObject body = new JSONObject();
                body.put("workout", s.workoutKey);
                body.put("reps", s.reps);
                body.put("duration_sec", s.durationSec);
                body.put("avg_hr_bpm", s.avgHrBpm);
                body.put("peak_hr_bpm", s.peakHrBpm);
                body.put("hrv_rmssd_ms", s.hrvMs);
                body.put("velocity_loss_pct", s.velocityLossPct);
                body.put("gyro_stability_score", s.gyroStability);
                body.put("load_kg", s.loadKg);
                body.put("sensor_source", s.sensorSource);
                api.postJson("/api/sessions/" + sessionId + "/sets", body, new SarvamApiClient.JsonCallback() {
                    @Override public void onSuccess(JSONObject json) {
                        JSONObject bm = json.optJSONObject("biomarkers");
                        double kcal = bm != null ? bm.optDouble("calories_kcal", s.caloriesKcal) : s.caloriesKcal;
                        String cue = String.format("Set logged. %d %s, %.1f calories.", s.reps, s.workoutName.toLowerCase(), kcal);
                        runOnUiThread(() -> dialView.showCoachBanner(cue, 3000));
                        speakViaBulbul(cue);
                    }
                    @Override public void onError(String message) {}
                });
            } catch (Exception ignored) {}
        }
    }

    @Override
    public void onFrameUpdated(SensorEngine.LiveState state) {
        if (dialView != null) {
            runOnUiThread(() -> dialView.updateState(state));
        }
    }

    // ---------------- Sarvam AI Live Calls ----------------

    private void triggerSarvamPrismCheck() {
        SensorEngine.LiveState s = engine.getState();
        try {
            JSONObject body = new JSONObject();
            body.put("workout", s.workoutKey);
            body.put("set_number", s.totalSets + 1);
            body.put("reps_completed", s.currentReps);
            body.put("hr_bpm", s.hrBpm);
            body.put("hr_zone", s.hrZone);
            body.put("hrv_rmssd_ms", s.hrvMs);
            body.put("velocity_loss_pct", s.velocityLossPct);
            body.put("gyro_stability_score", s.gyroStability);
            body.put("load_kg", s.loadKg);
            body.put("total_session_calories", s.totalCalories);
            body.put("total_session_reps", s.totalReps);

            api.postJson("/api/sarvam/fatigue-prism", body, new SarvamApiClient.JsonCallback() {
                @Override
                public void onSuccess(JSONObject json) {
                    float prob = (float) json.optDouble("fatigue_risk_prob", 0.2);
                    String zone = json.optString("biomarker_zone", "hypertrophy_sweet_spot");
                    String call = json.optString("next_set_call", "push_next_set");
                    runOnUiThread(() -> dialView.updatePrism(prob, zone, call));
                }
                @Override public void onError(String message) {}
            });
        } catch (Exception ignored) {}
    }

    private void speakViaBulbul(String text) {
        try {
            JSONObject body = new JSONObject();
            body.put("text", text);
            body.put("language_code", langCodes[langIdx]);
            body.put("pace", 1.08);
            api.postJson("/api/sarvam/speak", body, new SarvamApiClient.JsonCallback() {
                @Override
                public void onSuccess(JSONObject json) {
                    String b64 = json.optString("audio_base64", "");
                    if (!b64.isEmpty()) playWavBase64(b64);
                }
                @Override public void onError(String message) {}
            });
        } catch (Exception ignored) {}
    }

    private void playWavBase64(String b64) {
        try {
            byte[] wav = Base64.decode(b64, Base64.DEFAULT);
            File f = new File(getCacheDir(), "bulbul_cue.wav");
            try (FileOutputStream fos = new FileOutputStream(f)) {
                fos.write(wav);
            }
            runOnUiThread(() -> {
                try {
                    if (audioPlayer != null) {
                        audioPlayer.release();
                    }
                    audioPlayer = new MediaPlayer();
                    audioPlayer.setDataSource(f.getAbsolutePath());
                    audioPlayer.prepare();
                    audioPlayer.start();
                } catch (Exception ignored) {}
            });
        } catch (Exception ignored) {}
    }

    private void startVoiceRecord() {
        try {
            recFile = new File(getCacheDir(), "saaras_cmd.m4a");
            recorder = new MediaRecorder();
            recorder.setAudioSource(MediaRecorder.AudioSource.MIC);
            recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            recorder.setOutputFile(recFile.getAbsolutePath());
            recorder.prepare();
            recorder.start();
            isRecording = true;
            dialView.setMicListening(true);
            dialView.showCoachBanner("Listening (Saaras)…", 4000);
        } catch (Exception e) {
            isRecording = false;
            dialView.setMicListening(false);
            dialView.showCoachBanner("Mic unavailable", 2500);
        }
    }

    private void stopAndSendVoiceCommand() {
        try {
            if (recorder != null) {
                recorder.stop();
                recorder.release();
                recorder = null;
            }
        } catch (Exception ignored) {}
        isRecording = false;
        dialView.setMicListening(false);
        dialView.showCoachBanner("Saaras transcribing…", 3000);

        if (recFile == null || !recFile.exists()) return;
        try {
            SensorEngine.LiveState s = engine.getState();
            JSONObject ctx = new JSONObject();
            ctx.put("workout", s.workoutName);
            ctx.put("reps", s.currentReps);
            ctx.put("hr_bpm", Math.round(s.hrBpm));
            ctx.put("calories", Math.round(s.totalCalories * 10.0) / 10.0);
            ctx.put("load_kg", s.loadKg);

            api.uploadAudioCommand(recFile, "unknown", ctx, new SarvamApiClient.JsonCallback() {
                @Override
                public void onSuccess(JSONObject json) {
                    String reply = json.optString("spoken_reply", "Done");
                    if (!json.isNull("load_kg")) {
                        float kg = (float) json.optDouble("load_kg", s.loadKg);
                        runOnUiThread(() -> engine.setLoadKg(kg));
                    }
                    runOnUiThread(() -> dialView.showCoachBanner(reply, 3500));
                    speakViaBulbul(reply);
                }
                @Override
                public void onError(String message) {
                    runOnUiThread(() -> dialView.showCoachBanner("Voice cmd failed", 2500));
                }
            });
        } catch (Exception ignored) {}
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        demoStreamActive = false;
        mainHandler.removeCallbacksAndMessages(null);
        if (sensorManager != null) sensorManager.unregisterListener(engine);
        if (audioPlayer != null) audioPlayer.release();
    }
}
