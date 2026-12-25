package com.move.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

public class MainActivity extends Activity {
    private static final String DEFAULT_URL = "http://10.0.2.2:8000";
    private static final int REQ_PERMS = 1001;
    private static final int REQ_FILE_CHOOSER = 1002;

    private WebView webView;
    private LinearLayout splashView;
    private LinearLayout errorView;
    private PermissionRequest pendingWebPermission;
    private ValueCallback<Uri[]> filePathCallback;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        getWindow().setStatusBarColor(Color.parseColor("#080A0D"));
        getWindow().setNavigationBarColor(Color.parseColor("#080A0D"));

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#080A0D"));
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });

        // Main WebView
        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#080A0D"));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setAllowFileAccess(true);
        settings.setAllowContentAccess(true);
        settings.setDatabaseEnabled(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                splashView.setVisibility(View.GONE);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                super.onReceivedError(view, request, error);
                if (request.isForMainFrame()) {
                    splashView.setVisibility(View.GONE);
                    errorView.setVisibility(View.VISIBLE);
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(() -> {
                    if (hasCameraAndMic()) {
                        request.grant(request.getResources());
                    } else {
                        pendingWebPermission = request;
                        requestRuntimePermissions();
                    }
                });
            }

            @Override
            public boolean onShowFileChooser(
                WebView view,
                ValueCallback<Uri[]> callback,
                FileChooserParams params
            ) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                try {
                    startActivityForResult(params.createIntent(), REQ_FILE_CHOOSER);
                    return true;
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
            }
        });

        root.addView(
            webView,
            new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        );

        // Native 3D Logo Splash Overlay
        splashView = new LinearLayout(this);
        splashView.setOrientation(LinearLayout.VERTICAL);
        splashView.setGravity(Gravity.CENTER);
        splashView.setBackgroundColor(Color.parseColor("#080A0D"));

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.move_logo_3d);
        int logoPx = (int) (132 * getResources().getDisplayMetrics().density);
        LinearLayout.LayoutParams lpLogo = new LinearLayout.LayoutParams(logoPx, logoPx);
        lpLogo.bottomMargin = (int) (16 * getResources().getDisplayMetrics().density);
        splashView.addView(logo, lpLogo);

        TextView title = new TextView(this);
        title.setText("Move");
        title.setTextColor(Color.parseColor("#F3F6FA"));
        title.setTextSize(28f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setGravity(Gravity.CENTER);
        splashView.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("POWERED BY SARVAM AI");
        subtitle.setTextColor(Color.parseColor("#C8FF00"));
        subtitle.setTextSize(11f);
        subtitle.setLetterSpacing(0.16f);
        subtitle.setGravity(Gravity.CENTER);
        splashView.addView(subtitle);

        root.addView(
            splashView,
            new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        );

        // Retry overlay if server is offline
        errorView = new LinearLayout(this);
        errorView.setOrientation(LinearLayout.VERTICAL);
        errorView.setGravity(Gravity.CENTER);
        errorView.setBackgroundColor(Color.parseColor("#080A0D"));
        errorView.setPadding(64, 64, 64, 64);
        errorView.setVisibility(View.GONE);

        TextView errTitle = new TextView(this);
        errTitle.setText("Move server offline");
        errTitle.setTextColor(Color.parseColor("#F3F6FA"));
        errTitle.setTextSize(20f);
        errTitle.setTypeface(Typeface.DEFAULT_BOLD);
        errTitle.setGravity(Gravity.CENTER);
        errorView.addView(errTitle);

        TextView errDesc = new TextView(this);
        errDesc.setText("Start the Move backend on port 8000 and tap Retry.");
        errDesc.setTextColor(Color.parseColor("#8A97AA"));
        errDesc.setTextSize(14f);
        errDesc.setGravity(Gravity.CENTER);
        errDesc.setPadding(0, 16, 0, 32);
        errorView.addView(errDesc);

        Button retryBtn = new Button(this);
        retryBtn.setText("Retry Connection");
        retryBtn.setBackgroundColor(Color.parseColor("#C8FF00"));
        retryBtn.setTextColor(Color.parseColor("#080A0D"));
        retryBtn.setOnClickListener(v -> {
            errorView.setVisibility(View.GONE);
            splashView.setAlpha(1f);
            splashView.setVisibility(View.VISIBLE);
            webView.loadUrl(DEFAULT_URL);
        });
        errorView.addView(retryBtn);

        root.addView(
            errorView,
            new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        );

        setContentView(root);

        if (!hasCameraAndMic()) {
            requestRuntimePermissions();
        }
        webView.loadUrl(DEFAULT_URL);
    }

    private boolean hasCameraAndMic() {
        return checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
            && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private void requestRuntimePermissions() {
        requestPermissions(
            new String[] { Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO },
            REQ_PERMS
        );
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_PERMS && pendingWebPermission != null) {
            if (hasCameraAndMic()) {
                pendingWebPermission.grant(pendingWebPermission.getResources());
            } else {
                pendingWebPermission.deny();
            }
            pendingWebPermission = null;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_FILE_CHOOSER && filePathCallback != null) {
            Uri[] results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
