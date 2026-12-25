package com.move.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.view.MotionEvent;
import android.view.View;

/**
 * Pure 60 FPS Circular OLED Watch UI (Samsung Galaxy Watch Ultra / Apple Watch Ultra aesthetic).
 * Zero WebView, zero camera, zero cluttered forms.
 */
public class WatchDialView extends View {

    public interface ActionListener {
        void onToggleWorkout();
        void onMicTap();
        void onCoachTap();
        void onCycleLoad();
        void onCycleLang();
    }

    private final ActionListener actions;
    private SensorEngine.LiveState state = new SensorEngine.LiveState();

    // Sarvam Prism live biomarker readout
    private float prismFatigueProb = 0.14f;
    private String prismZone = "PRIMED";
    private String prismCall = "READY";
    private String coachToast = "";
    private long coachToastUntilMs = 0L;

    // Interactive state
    private boolean micListening = false;
    private String langLabel = "EN";
    private float repPopScale = 1.0f;

    // Hit targets (computed dynamically per layout for both round watch & phone screen)
    private final RectF btnPlay = new RectF();
    private final RectF btnMic = new RectF();
    private final RectF btnCoach = new RectF();
    private final RectF pillLoad = new RectF();
    private final RectF pillLang = new RectF();

    private final Paint pBg = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pRingBg = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pRingCal = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pRingHr = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pText = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pWave = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pBtn = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pBezel = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path wavePath = new Path();
    private final Bitmap logoBmp;

    public WatchDialView(Context context, ActionListener actions) {
        super(context);
        this.actions = actions;
        this.logoBmp = BitmapFactory.decodeResource(getResources(), R.drawable.move_logo_3d);

        pBg.setColor(Color.BLACK);

        pBezel.setStyle(Paint.Style.STROKE);
        pBezel.setColor(Color.parseColor("#1D2430"));

        pRingBg.setStyle(Paint.Style.STROKE);
        pRingBg.setStrokeCap(Paint.Cap.ROUND);
        pRingBg.setColor(Color.parseColor("#171D26"));

        pRingCal.setStyle(Paint.Style.STROKE);
        pRingCal.setStrokeCap(Paint.Cap.ROUND);
        pRingCal.setColor(Color.parseColor("#C8FF00"));

        pRingHr.setStyle(Paint.Style.STROKE);
        pRingHr.setStrokeCap(Paint.Cap.ROUND);

        pWave.setStyle(Paint.Style.STROKE);
        pWave.setStrokeCap(Paint.Cap.ROUND);
        pWave.setStrokeJoin(Paint.Join.ROUND);
        pWave.setColor(Color.parseColor("#C8FF00"));

        pText.setTextAlign(Paint.Align.CENTER);
    }

    public void updateState(SensorEngine.LiveState s) {
        this.state = s;
        postInvalidateOnAnimation();
    }

    public void triggerRepPop() {
        this.repPopScale = 1.18f;
        postInvalidateOnAnimation();
    }

    public void updatePrism(float prob, String zone, String call) {
        this.prismFatigueProb = prob;
        this.prismZone = zone.replace("_", " ").toUpperCase();
        this.prismCall = call.replace("_", " ").toUpperCase();
        postInvalidate();
    }

    public void showCoachBanner(String text, long durationMs) {
        this.coachToast = text;
        this.coachToastUntilMs = System.currentTimeMillis() + durationMs;
        postInvalidate();
    }

    public void setMicListening(boolean listening) {
        this.micListening = listening;
        postInvalidate();
    }

    public void setLangLabel(String label) {
        this.langLabel = label;
        postInvalidate();
    }

    private int zoneColor(int zone) {
        switch (zone) {
            case 1: return Color.parseColor("#38BDF8");
            case 2: return Color.parseColor("#22C55E");
            case 3: return Color.parseColor("#C8FF00");
            case 4: return Color.parseColor("#F59E0B");
            default: return Color.parseColor("#EF4444");
        }
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        int w = getWidth();
        int h = getHeight();
        c.drawColor(Color.BLACK);

        float cx = w / 2f;
        float cy = h / 2f;
        float dialSize = Math.min(w, h);
        float R = dialSize * 0.485f;
        boolean isPhoneLayout = h > w * 1.25f;
        if (isPhoneLayout) {
            cy = R + dialSize * 0.12f;
        }

        // Subtle dark titanium circular watch casing (visible nicely on phones too)
        pBezel.setStrokeWidth(R * 0.018f);
        c.drawCircle(cx, cy, R, pBezel);

        // 1. Dual Outer Bezel Telemetry Rings (Calorie Burn + HR/Prism Zone)
        float ringStroke = R * 0.052f;
        pRingBg.setStrokeWidth(ringStroke);
        pRingCal.setStrokeWidth(ringStroke);
        pRingHr.setStrokeWidth(ringStroke * 0.68f);

        RectF outerRect = new RectF(cx - R * 0.92f, cy - R * 0.92f, cx + R * 0.92f, cy + R * 0.92f);
        RectF innerRect = new RectF(cx - R * 0.835f, cy - R * 0.835f, cx + R * 0.835f, cy + R * 0.835f);

        // Background tracks (270 deg horseshoe open at bottom for controls)
        c.drawArc(outerRect, 135f, 270f, false, pRingBg);
        pRingBg.setStrokeWidth(ringStroke * 0.68f);
        c.drawArc(innerRect, 135f, 270f, false, pRingBg);

        // Calorie progress arc
        float calFrac = Math.min(1f, Math.max(0.02f, state.totalCalories / Math.max(20f, state.calorieGoal)));
        c.drawArc(outerRect, 135f, 270f * calFrac, false, pRingCal);

        // HR / Fatigue arc
        pRingHr.setColor(zoneColor(state.hrZone));
        float hrFrac = Math.min(1f, Math.max(0.08f, (state.hrBpm - 55f) / 135f));
        c.drawArc(innerRect, 135f, 270f * hrFrac, false, pRingHr);

        // 2. Top Brand Mark + Auto-Detected Workout Title
        if (!state.isRunning && state.totalReps == 0 && logoBmp != null) {
            // Standby splash watch face with circular-clipped 3D Move emblem
            float logoR = R * 0.25f;
            float logoCy = cy - R * 0.25f;
            RectF dst = new RectF(cx - logoR, logoCy - logoR, cx + logoR, logoCy + logoR);
            c.save();
            Path clip = new Path();
            clip.addCircle(cx, logoCy, logoR, Path.Direction.CW);
            c.clipPath(clip);
            c.drawBitmap(logoBmp, null, dst, null);
            c.restore();
            pBezel.setStrokeWidth(R * 0.012f);
            c.drawCircle(cx, logoCy, logoR, pBezel);

            pText.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
            pText.setColor(Color.WHITE);
            pText.setTextSize(R * 0.165f);
            c.drawText("Move", cx, cy + R * 0.14f, pText);

            pText.setTypeface(Typeface.MONOSPACE);
            pText.setColor(Color.parseColor("#8A97AA"));
            pText.setTextSize(R * 0.056f);
            c.drawText("IMU + BIOMARKER WATCH", cx, cy + R * 0.26f, pText);

            pText.setColor(Color.parseColor("#C8FF00"));
            pText.setTextSize(R * 0.052f);
            c.drawText("TAP START · ZERO CAMERA", cx, cy + R * 0.37f, pText);
        } else {
            // Active Workout Pure-OLED Watch Telemetry
            pText.setTypeface(Typeface.MONOSPACE);
            pText.setTextSize(R * 0.056f);
            pText.setColor(Color.parseColor("#C8FF00"));
            String sensorTag = state.isHardwareSensor ? "IMU 50Hz · LIVE" : "WATCH IMU · LIVE";
            c.drawText(sensorTag, cx, cy - R * 0.62f, pText);

            pText.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
            pText.setTextSize(R * 0.095f);
            pText.setColor(Color.WHITE);
            c.drawText(state.workoutName, cx, cy - R * 0.48f, pText);

            // Giant Tabular Rep Counter
            if (repPopScale > 1.005f) {
                repPopScale += (1.0f - repPopScale) * 0.22f;
                postInvalidateOnAnimation();
            } else {
                repPopScale = 1.0f;
            }
            pText.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
            pText.setTextSize(R * 0.39f * repPopScale);
            pText.setColor(Color.WHITE);
            c.drawText(String.valueOf(state.currentReps), cx, cy - R * 0.02f, pText);

            // Flanking Set & VBT Velocity-Loss readouts
            pText.setTypeface(Typeface.MONOSPACE);
            pText.setTextSize(R * 0.060f);
            pText.setColor(Color.parseColor("#94A3B8"));
            c.drawText("SET " + (state.totalSets + 1), cx - R * 0.44f, cy - R * 0.14f, pText);
            c.drawText(String.format("-%d%% VEL", Math.round(state.velocityLossPct)), cx + R * 0.44f, cy - R * 0.14f, pText);

            pText.setTextSize(R * 0.050f);
            pText.setColor(Color.parseColor("#64748B"));
            c.drawText("REPS", cx, cy + R * 0.07f, pText);

            // Biomarker Trio Row: Heart Rate | Calories | HRV
            float rowY = cy + R * 0.25f;
            float colOff = R * 0.42f;

            pText.setTypeface(Typeface.MONOSPACE);
            pText.setTextSize(R * 0.092f);
            pText.setColor(zoneColor(state.hrZone));
            c.drawText(String.format("%d", Math.round(state.hrBpm)), cx - colOff, rowY, pText);

            pText.setColor(Color.parseColor("#C8FF00"));
            c.drawText(String.format("%.1f", state.totalCalories), cx, rowY, pText);

            pText.setColor(Color.parseColor("#38BDF8"));
            c.drawText(String.format("%d", Math.round(state.hrvMs)), cx + colOff, rowY, pText);

            pText.setTextSize(R * 0.047f);
            pText.setColor(Color.parseColor("#8A97AA"));
            c.drawText("BPM Z" + state.hrZone, cx - colOff, rowY + R * 0.08f, pText);
            c.drawText("KCAL", cx, rowY + R * 0.08f, pText);
            c.drawText("HRV MS", cx + colOff, rowY + R * 0.08f, pText);

            // Live 50Hz IMU Oscilloscope Waveform
            float waveTop = cy + R * 0.39f;
            float waveH = R * 0.12f;
            float waveW = R * 1.04f;
            float startX = cx - waveW / 2f;
            wavePath.reset();
            int n = state.waveSamples.length;
            for (int i = 0; i < n; i++) {
                float x = startX + (waveW * i) / (n - 1);
                float y = waveTop + waveH / 2f - state.waveSamples[i] * (waveH * 0.46f);
                if (i == 0) wavePath.moveTo(x, y);
                else wavePath.lineTo(x, y);
            }
            pWave.setStrokeWidth(R * 0.015f);
            c.drawPath(wavePath, pWave);

            // Sarvam Prism Calibrated Fatigue Pill
            pText.setTextSize(R * 0.050f);
            int riskPct = Math.round(prismFatigueProb * 100f);
            pText.setColor(riskPct >= 65 ? Color.parseColor("#EF4444") : riskPct >= 35 ? Color.parseColor("#F59E0B") : Color.parseColor("#22C55E"));
            String prismLine = String.format("PRISM %d%% RISK · %s", riskPct, prismCall);
            if (state.restCountdownSec > 0.2f) {
                prismLine = String.format("REST · AUTO-LOG IN %.0fs", state.restCountdownSec);
                pText.setColor(Color.parseColor("#38BDF8"));
            }
            c.drawText(prismLine, cx, cy + R * 0.59f, pText);
        }

        // 3. Bottom Watch Action Controls (3 Clean Circular Buttons)
        float btnY = cy + R * 0.78f;
        float rMain = R * 0.145f;
        float rSide = R * 0.115f;

        btnPlay.set(cx - rMain, btnY - rMain, cx + rMain, btnY + rMain);
        btnMic.set(cx - R * 0.36f - rSide, btnY - rSide, cx - R * 0.36f + rSide, btnY + rSide);
        btnCoach.set(cx + R * 0.36f - rSide, btnY - rSide, cx + R * 0.36f + rSide, btnY + rSide);

        // Play / Stop Button
        pBtn.setStyle(Paint.Style.FILL);
        pBtn.setColor(state.isRunning ? Color.parseColor("#1D2430") : Color.parseColor("#C8FF00"));
        c.drawCircle(btnPlay.centerX(), btnPlay.centerY(), rMain, pBtn);
        pText.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
        pText.setTextSize(R * 0.068f);
        pText.setColor(state.isRunning ? Color.WHITE : Color.BLACK);
        c.drawText(state.isRunning ? "STOP" : "START", btnPlay.centerX(), btnPlay.centerY() + R * 0.025f, pText);

        // Saaras Mic Button
        pBtn.setColor(micListening ? Color.parseColor("#EF4444") : Color.parseColor("#151B24"));
        c.drawCircle(btnMic.centerX(), btnMic.centerY(), rSide, pBtn);
        pBezel.setStrokeWidth(R * 0.012f);
        c.drawCircle(btnMic.centerX(), btnMic.centerY(), rSide, pBezel);
        pText.setTextSize(R * 0.056f);
        pText.setColor(Color.WHITE);
        c.drawText(micListening ? "REC" : "MIC", btnMic.centerX(), btnMic.centerY() + R * 0.02f, pText);

        // Sarvam 105B Coach Button
        pBtn.setColor(Color.parseColor("#151B24"));
        c.drawCircle(btnCoach.centerX(), btnCoach.centerY(), rSide, pBtn);
        c.drawCircle(btnCoach.centerX(), btnCoach.centerY(), rSide, pBezel);
        pText.setColor(Color.parseColor("#C8FF00"));
        c.drawText("AI", btnCoach.centerX(), btnCoach.centerY() + R * 0.02f, pText);

        // 4. Compact Companion Strip (only shown on tall phone screens below circular watch bezel)
        if (isPhoneLayout) {
            float stripTop = cy + R + dialSize * 0.08f;
            float pillW = w * 0.41f;
            float pillH = dialSize * 0.115f;

            pillLoad.set(cx - pillW - 12f, stripTop, cx - 12f, stripTop + pillH);
            pillLang.set(cx + 12f, stripTop, cx + pillW + 12f, stripTop + pillH);

            pBtn.setColor(Color.parseColor("#10141B"));
            c.drawRoundRect(pillLoad, 22f, 22f, pBtn);
            c.drawRoundRect(pillLang, 22f, 22f, pBtn);
            c.drawRoundRect(pillLoad, 22f, 22f, pBezel);
            c.drawRoundRect(pillLang, 22f, 22f, pBezel);

            pText.setTypeface(Typeface.MONOSPACE);
            pText.setTextSize(dialSize * 0.033f);
            pText.setColor(Color.WHITE);
            c.drawText(String.format("LOAD: %.0f KG", state.loadKg), pillLoad.centerX(), pillLoad.centerY() + 10f, pText);
            c.drawText("VOICE: " + langLabel, pillLang.centerX(), pillLang.centerY() + 10f, pText);

            // Live Biomarker Summary Card below pills
            float cardTop = stripTop + pillH + 22f;
            RectF card = new RectF(cx - pillW - 12f, cardTop, cx + pillW + 12f, Math.min(h - 28f, cardTop + dialSize * 0.36f));
            c.drawRoundRect(card, 26f, 26f, pBtn);
            c.drawRoundRect(card, 26f, 26f, pBezel);

            pText.setTextSize(dialSize * 0.028f);
            pText.setColor(Color.parseColor("#8A97AA"));
            c.drawText("SARVAM BIOMARKER ENGINE · ZERO CAMERA", cx, cardTop + dialSize * 0.07f, pText);

            pText.setTextSize(dialSize * 0.036f);
            pText.setColor(Color.parseColor("#C8FF00"));
            c.drawText(
                String.format("%d SETS · %d REPS · %.1f KCAL", state.totalSets, state.totalReps, state.totalCalories),
                cx, cardTop + dialSize * 0.155f, pText
            );

            pText.setTextSize(dialSize * 0.031f);
            pText.setColor(Color.WHITE);
            String note = (System.currentTimeMillis() < coachToastUntilMs && !coachToast.isEmpty())
                ? coachToast
                : String.format("Prism Zone: %s | Gyro Stability: %.0f%%", prismZone, state.gyroStability);
            if (note.length() > 46) note = note.substring(0, 45) + "…";
            c.drawText(note, cx, cardTop + dialSize * 0.245f, pText);

            pText.setTextSize(dialSize * 0.025f);
            pText.setColor(Color.parseColor("#64748B"));
            c.drawText("sarvam-prism · bulbul:v3 · saaras:v4 · sarvam-105b", cx, cardTop + dialSize * 0.315f, pText);
        } else {
            // On circular watch screen: tiny subtle toast pill near bottom when Sarvam speaks
            if (System.currentTimeMillis() < coachToastUntilMs && !coachToast.isEmpty()) {
                pText.setTypeface(Typeface.MONOSPACE);
                pText.setTextSize(R * 0.048f);
                pText.setColor(Color.parseColor("#C8FF00"));
                String shortMsg = coachToast.length() > 28 ? coachToast.substring(0, 27) + "…" : coachToast;
                c.drawText(shortMsg, cx, cy - R * 0.36f, pText);
            }
        }
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event.getAction() == MotionEvent.ACTION_UP) {
            float x = event.getX();
            float y = event.getY();
            if (btnPlay.contains(x, y)) {
                actions.onToggleWorkout();
                return true;
            }
            if (btnMic.contains(x, y)) {
                actions.onMicTap();
                return true;
            }
            if (btnCoach.contains(x, y)) {
                actions.onCoachTap();
                return true;
            }
            if (pillLoad.contains(x, y)) {
                actions.onCycleLoad();
                return true;
            }
            if (pillLang.contains(x, y)) {
                actions.onCycleLang();
                return true;
            }
        }
        return true;
    }
}
