package com.hellobus.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.net.URISyntaxException;

/**
 * Hello Bus app: shows the Hello Bus website (the same site as in the browser), so booking,
 * PhonePe payment and "My tickets" work exactly as on the web. Links to UPI apps, WhatsApp
 * and the phone dialer open those apps. Without internet it shows a Gujarati retry page.
 */
public class MainActivity extends Activity {
    private static final String OFFLINE = "file:///android_asset/offline.html";
    private static final String PREFS = "hellobus";

    private WebView web;
    private String lastUrl;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.brand));   // shows behind the status bar
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        keepClearOfSystemBars(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);           // "My tickets" and the OTP sign-in live in localStorage
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setUserAgentString(s.getUserAgentString() + " HelloBusApp/" + BuildConfig.VERSION_NAME);
        CookieManager.getInstance().setAcceptCookie(true);

        web.setWebChromeClient(new WebChromeClient());   // shows the site's alert/confirm dialogs
        web.setWebViewClient(new Client());

        if (state != null) {
            web.restoreState(state);
        } else {
            openHome(getIntent());
        }
        setUpBack();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openHome(intent);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    private String siteUrl() {
        String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString("site_url", "");
        return !saved.isEmpty() ? saved : BuildConfig.SITE_URL;
    }

    /** The site's start page; a link like https://site/index.html?paid=... opened from outside goes there too. */
    private void openHome(Intent intent) {
        String site = siteUrl();
        if (site.isEmpty()) {
            web.loadUrl(OFFLINE + "?setup=1");
            return;
        }
        Uri data = intent == null ? null : intent.getData();
        if (data != null && data.toString().startsWith(site)) {
            web.loadUrl(data.toString());
        } else {
            web.loadUrl(site.endsWith("/") ? site : site + "/");
        }
    }

    private void keepClearOfSystemBars(View root) {
        // Android 15+ draws apps edge to edge: pad the page so the status and navigation bars
        // (and the keyboard) do not cover it.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets b = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                v.setPadding(b.left, b.top, b.right, b.bottom);
                return WindowInsets.CONSUMED;
            });
        }
    }

    private void setUpBack() {
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
    }

    // Android 12 and older; Android 13+ uses the callback registered in setUpBack().
    @SuppressLint("GestureBackNavigation")
    @SuppressWarnings("deprecation")
    @Override
    public void onBackPressed() {
        goBack();
    }

    private void goBack() {
        if (web.canGoBack() && !OFFLINE.equals(web.getUrl())) {
            web.goBack();
        } else {
            finish();
        }
    }

    /** upi:, intent:, tel:, whatsapp: and similar links open the matching app. */
    private boolean openOutside(String url) {
        try {
            Intent i;
            if (url.startsWith("intent:")) {
                i = Intent.parseUri(url, Intent.URI_INTENT_SCHEME);
                i.addCategory(Intent.CATEGORY_BROWSABLE);
                i.setComponent(null);
                i.setSelector(null);
                try {
                    startActivity(i);
                } catch (ActivityNotFoundException e) {
                    String fallback = i.getStringExtra("browser_fallback_url");
                    if (fallback != null && fallback.startsWith("https://")) web.loadUrl(fallback);
                    else noApp(url);
                }
                return true;
            }
            i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addCategory(Intent.CATEGORY_BROWSABLE);
            if (url.startsWith("upi:")) {
                // Let the customer choose GPay, PhonePe, Paytm, BHIM...
                startActivity(Intent.createChooser(i, getString(R.string.pay_with)));
            } else {
                startActivity(i);
            }
        } catch (ActivityNotFoundException | URISyntaxException e) {
            noApp(url);
        }
        return true;
    }

    private void noApp(String url) {
        Toast.makeText(this, url.contains("upi") ? R.string.no_upi_app : R.string.no_app,
                Toast.LENGTH_LONG).show();
    }

    /** Buttons on the offline / setup page (only that page may use them). */
    private boolean offlineAction(Uri u) {
        if ("retry".equals(u.getHost())) {
            if (lastUrl != null && !lastUrl.startsWith(OFFLINE)) web.loadUrl(lastUrl);
            else openHome(null);
        } else if ("set".equals(u.getHost())) {
            String url = u.getQueryParameter("url");
            if (url != null && url.matches("^https?://[^\\s\"']+$")) {
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("site_url", url.trim()).apply();
                lastUrl = null;
                openHome(null);
            }
        }
        return true;
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            String scheme = u.getScheme() == null ? "" : u.getScheme();
            if (scheme.equals("hellobus")) {
                String cur = view.getUrl();
                return cur != null && cur.startsWith(OFFLINE) ? offlineAction(u) : true;
            }
            if (scheme.equals("https") || scheme.equals("http")) {
                return false;      // the site and PhonePe's payment pages stay in the app
            }
            return openOutside(u.toString());
        }

        @Override
        public void onPageStarted(WebView view, String url, Bitmap favicon) {
            if (url != null && !url.startsWith(OFFLINE)) lastUrl = url;
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
            if (req.isForMainFrame()) {
                view.loadUrl(OFFLINE);
            }
        }
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    static {
        // Lets a developer inspect the page from a computer with chrome://inspect (test builds only).
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true);
    }
}
