package com.move.app;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Lightweight zero-dependency HTTP client talking to the Move Sarvam AI backend.
 */
public class SarvamApiClient {
    public interface JsonCallback {
        void onSuccess(JSONObject json);
        void onError(String message);
    }

    private final String baseUrl;
    private final ExecutorService pool = Executors.newFixedThreadPool(3);

    public SarvamApiClient(String baseUrl) {
        this.baseUrl = baseUrl;
    }

    public void postJson(String path, JSONObject body, JsonCallback cb) {
        pool.execute(() -> {
            try {
                URL url = new URL(baseUrl + path);
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(12000);
                conn.setReadTimeout(45000);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");

                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(bytes);
                }

                int code = conn.getResponseCode();
                InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
                String resp = readAll(is);
                if (code >= 200 && code < 300) {
                    cb.onSuccess(new JSONObject(resp));
                } else {
                    cb.onError("HTTP " + code + ": " + resp);
                }
            } catch (Exception e) {
                cb.onError(e.getMessage() != null ? e.getMessage() : e.toString());
            }
        });
    }

    public void uploadAudioCommand(File audioFile, String langCode, JSONObject contextJson, JsonCallback cb) {
        pool.execute(() -> {
            String boundary = "----MoveWatchBoundary" + System.currentTimeMillis();
            try {
                URL url = new URL(baseUrl + "/api/sarvam/voice-command");
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setConnectTimeout(12000);
                conn.setReadTimeout(45000);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);

                ByteArrayOutputStream baos = new ByteArrayOutputStream();
                writeFormField(baos, boundary, "language_code", langCode);
                writeFormField(baos, boundary, "context_json", contextJson.toString());

                baos.write(("--" + boundary + "\r\n").getBytes(StandardCharsets.UTF_8));
                baos.write(("Content-Disposition: form-data; name=\"audio\"; filename=\"" + audioFile.getName() + "\"\r\n").getBytes(StandardCharsets.UTF_8));
                baos.write("Content-Type: audio/mp4\r\n\r\n".getBytes(StandardCharsets.UTF_8));
                try (FileInputStream fis = new FileInputStream(audioFile)) {
                    byte[] buf = new byte[4096];
                    int r;
                    while ((r = fis.read(buf)) != -1) baos.write(buf, 0, r);
                }
                baos.write(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));

                try (OutputStream os = conn.getOutputStream()) {
                    os.write(baos.toByteArray());
                }

                int code = conn.getResponseCode();
                InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
                String resp = readAll(is);
                if (code >= 200 && code < 300) {
                    cb.onSuccess(new JSONObject(resp));
                } else {
                    cb.onError("HTTP " + code + ": " + resp);
                }
            } catch (Exception e) {
                cb.onError(e.getMessage() != null ? e.getMessage() : e.toString());
            }
        });
    }

    private void writeFormField(ByteArrayOutputStream out, String boundary, String name, String val) throws Exception {
        out.write(("--" + boundary + "\r\n").getBytes(StandardCharsets.UTF_8));
        out.write(("Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        out.write((val + "\r\n").getBytes(StandardCharsets.UTF_8));
    }

    private String readAll(InputStream is) throws Exception {
        if (is == null) return "";
        StringBuilder sb = new StringBuilder();
        try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
            String line;
            while ((line = br.readLine()) != null) sb.append(line);
        }
        return sb.toString();
    }
}
