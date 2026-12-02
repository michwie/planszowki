package pl.michwie.planszowki;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.VibrationEffect;
import android.provider.MediaStore;
import android.provider.Settings;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import android.os.Vibrator;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import android.app.PendingIntent;
import android.content.pm.PackageInstaller;

import androidx.webkit.WebViewAssetLoader;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.ref.WeakReference;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Cała aplikacja to strona z folderu assets/www, wyświetlana w WebView.
 * Pliki są serwowane pod bezpiecznym adresem https://appassets.androidplatform.net,
 * dzięki czemu działa zapis logowania i pamięć podręczna Firebase.
 */
public class MainActivity extends Activity {

    private static final String HOST = "appassets.androidplatform.net";
    private static final String START_URL = "https://" + HOST + "/assets/www/index.html";

    private WebView web;
    private FrameLayout root;
    static WeakReference<MainActivity> current = new WeakReference<>(null);   // dla odbiornika statusu instalacji
    private File pendingApk;          // pobrana aktualizacja czekająca na instalację
    private boolean waitingPermission; // czekamy, aż użytkownik zezwoli na instalowanie aplikacji
    private static final int REQ_COVER = 42;
    private static final int REQ_SAVE = 43;
    private static final int REQ_OPEN = 44;
    private String pendingSaveText = null;
    private File cameraFile = null;   // pełne zdjęcie z aparatu (okładka)
    private static final int COVER_PX = 800, COVER_MAX_CHARS = 700000;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        cleanupUpdates();   // po instalacji (lub porzuceniu) aktualizacji plik jest usuwany przy następnym starcie
        current = new WeakReference<>(this);
        // aplikacja otwarta – powiadomienie „zaktualizowano” nie jest już potrzebne
        try {
            android.app.NotificationManager nm = (android.app.NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.cancel(UpdatedReceiver.NOTIF_ID);
        } catch (Exception ignored) { }

        root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(2, 5, 3));
        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(2, 5, 3));
        root.addView(web, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);

        // Odsuń stronę od paska stanu, paska nawigacji i klawiatury (Android 15 rysuje "od krawędzi do krawędzi").
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            int top, bottom, left, right;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                top = i.top; bottom = i.bottom; left = i.left; right = i.right;
            } else {
                top = insets.getSystemWindowInsetTop(); bottom = insets.getSystemWindowInsetBottom();
                left = insets.getSystemWindowInsetLeft(); right = insets.getSystemWindowInsetRight();
            }
            v.setPadding(left, top, right, bottom);
            return insets;
        });

        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .setDomain(HOST)
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(true);
        s.setTextZoom(100);

        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (HOST.equals(u.getHost())) return false;
                openExternal(u.toString());   // linki zewnętrzne -> przeglądarka
                return true;
            }
        });

        web.addJavascriptInterface(new Bridge(), "Android");

        if (savedInstanceState != null) web.restoreState(savedInstanceState);
        else web.loadUrl(START_URL);
    }

    private void openExternal(String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception ignored) { }
    }

    private File updatesDir() { return new File(getCacheDir(), "updates"); }

    private void cleanupUpdates() {
        File[] files = updatesDir().listFiles();
        if (files != null) for (File f : files) //noinspection ResultOfMethodCallIgnored
            f.delete();
    }

    void js(String code) {
        runOnUiThread(() -> { if (web != null) web.evaluateJavascript(code, null); });
    }

    /**
     * Instaluje pobrany plik przez PackageInstaller. Gdy Planszomat sam zainstalował poprzednią wersję
     * (Android 12+), aktualizacja przechodzi bez pytania; za pierwszym razem system pokaże okno potwierdzenia.
     * Po przekazaniu pliku do instalatora kopia w pamięci aplikacji jest od razu usuwana.
     */
    private void installApk(File f) {
        pendingApk = f;
        if (!getPackageManager().canRequestPackageInstalls()) {
            waitingPermission = true;
            js("window.updProgress&&updProgress(-2)");
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
            } catch (Exception ignored) { }
            return;
        }
        js("window.updProgress&&updProgress(100)");
        new Thread(() -> {
            try {
                PackageInstaller pi = getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                params.setAppPackageName(getPackageName());
                if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                int id = pi.createSession(params);
                try (PackageInstaller.Session session = pi.openSession(id)) {
                    try (InputStream in = new FileInputStream(f); OutputStream out = session.openWrite("planszomat.apk", 0, f.length())) {
                        byte[] buf = new byte[64 * 1024]; int n;
                        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                        session.fsync(out);
                    }
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    PendingIntent status = PendingIntent.getBroadcast(this, id, new Intent(this, InstallReceiver.class), flags);
                    session.commit(status.getIntentSender());
                }
                //noinspection ResultOfMethodCallIgnored
                f.delete();
                pendingApk = null;
            } catch (Exception e) {
                js("window.updProgress&&updProgress(-1)");
            }
        }).start();
    }

    /** Okładka gry: galeria lub aparat → JPEG (maks. 800 px, jedna kompresja, prawidłowy obrót) → do strony jako data URL. */
    private void pickCover() {
        Intent gallery = new Intent(Intent.ACTION_GET_CONTENT);
        gallery.setType("image/*");
        gallery.addCategory(Intent.CATEGORY_OPENABLE);
        Intent chooser = Intent.createChooser(gallery, "Okładka gry");
        Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        cameraFile = null;
        if (camera.resolveActivity(getPackageManager()) != null) {
            // aparat zapisuje pełne zdjęcie do pliku (bez tego Android zwraca tylko małą miniaturkę)
            try {
                File dir = new File(getCacheDir(), "shared");
                //noinspection ResultOfMethodCallIgnored
                dir.mkdirs();
                cameraFile = new File(dir, "camera.jpg");
                if (cameraFile.exists()) //noinspection ResultOfMethodCallIgnored
                    cameraFile.delete();
                Uri out = androidx.core.content.FileProvider.getUriForFile(this, getPackageName() + ".files", cameraFile);
                camera.putExtra(MediaStore.EXTRA_OUTPUT, out);
                camera.setClipData(ClipData.newRawUri("", out));
                camera.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception e) { cameraFile = null; }
            chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
        }
        try { startActivityForResult(chooser, REQ_COVER); }
        catch (Exception e) { js("window.onCover&&onCover(null)"); }
    }

    private InputStream openCoverStream(Uri picked, File cam) throws Exception {
        return picked != null ? getContentResolver().openInputStream(picked) : new FileInputStream(cam);
    }

    /** Kopia zapasowa: zapis tekstu do pliku wybranego przez użytkownika (systemowe okno „Zapisz”). */
    private void saveTextFile(String name, String text) {
        pendingSaveText = text;
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_TITLE, name);
        try { startActivityForResult(i, REQ_SAVE); }
        catch (Exception e) { pendingSaveText = null; js("window.onFileSaved&&onFileSaved(false)"); }
    }

    /** Kopia zapasowa: wybór pliku tekstowego i przekazanie jego treści do strony. */
    private void openTextFile() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"text/plain", "text/*", "application/octet-stream"});
        try { startActivityForResult(i, REQ_OPEN); }
        catch (Exception e) { js("window.onTextFile&&onTextFile(null)"); }
    }

    private void handleFileResult(int requestCode, int resultCode, Intent data) {
        Uri uri = (resultCode == RESULT_OK && data != null) ? data.getData() : null;
        if (requestCode == REQ_SAVE) {
            final String text = pendingSaveText; pendingSaveText = null;
            if (uri == null || text == null) { js("window.onFileSaved&&onFileSaved(false)"); return; }
            new Thread(() -> {
                boolean ok = false;
                try (OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                    if (out != null) { out.write(text.getBytes(java.nio.charset.StandardCharsets.UTF_8)); ok = true; }
                } catch (Exception ignored) {}
                js("window.onFileSaved&&onFileSaved(" + ok + ")");
            }).start();
        } else {
            if (uri == null) { js("window.onTextFile&&onTextFile(null)"); return; }
            new Thread(() -> {
                try (InputStream in = getContentResolver().openInputStream(uri)) {
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    byte[] buf = new byte[8192]; int n, total = 0;
                    while (in != null && (n = in.read(buf)) > 0) { bos.write(buf, 0, n); total += n; if (total > 20 * 1024 * 1024) throw new Exception("too big"); }
                    String text = new String(bos.toByteArray(), java.nio.charset.StandardCharsets.UTF_8);
                    js("window.onTextFile&&onTextFile(" + org.json.JSONObject.quote(text) + ")");
                } catch (Exception e) {
                    js("window.onTextFile&&onTextFile(null)");
                }
            }).start();
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_SAVE || requestCode == REQ_OPEN) { handleFileResult(requestCode, resultCode, data); return; }
        if (requestCode != REQ_COVER) return;
        final File cam = cameraFile; cameraFile = null;
        final Uri picked = (data != null) ? data.getData() : null;
        final boolean fromCamera = picked == null && cam != null && cam.exists() && cam.length() > 0;
        if (resultCode != RESULT_OK || (picked == null && !fromCamera && (data == null || data.getExtras() == null))) { js("window.onCover&&onCover(null)"); return; }
        new Thread(() -> {
            try {
                Bitmap bmp = null; int orient = ExifInterface.ORIENTATION_NORMAL;
                if (picked != null || fromCamera) {
                    // wczytanie z próbkowaniem (oszczędność pamięci), potem dokładne skalowanie do 800 px
                    BitmapFactory.Options o = new BitmapFactory.Options(); o.inJustDecodeBounds = true;
                    try (InputStream in = openCoverStream(picked, cam)) { BitmapFactory.decodeStream(in, null, o); }
                    int sample = 1; while (Math.max(o.outWidth, o.outHeight) / (sample * 2) >= COVER_PX) sample *= 2;
                    BitmapFactory.Options o2 = new BitmapFactory.Options(); o2.inSampleSize = sample;
                    try (InputStream in = openCoverStream(picked, cam)) { bmp = BitmapFactory.decodeStream(in, null, o2); }
                    try (InputStream in = openCoverStream(picked, cam)) { orient = new ExifInterface(in).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL); }
                    catch (Exception ignored) {}
                } else {
                    Object b = data.getExtras().get("data");   // awaryjnie: miniatura z aparatu
                    if (b instanceof Bitmap) bmp = (Bitmap) b;
                }
                if (cam != null) //noinspection ResultOfMethodCallIgnored
                    cam.delete();
                if (bmp == null) { js("window.onCover&&onCover(null)"); return; }
                float k = (float) COVER_PX / Math.max(bmp.getWidth(), bmp.getHeight());
                Matrix m = new Matrix();
                if (k < 1) m.postScale(k, k);
                switch (orient) {
                    case ExifInterface.ORIENTATION_ROTATE_90: m.postRotate(90); break;
                    case ExifInterface.ORIENTATION_ROTATE_180: m.postRotate(180); break;
                    case ExifInterface.ORIENTATION_ROTATE_270: m.postRotate(270); break;
                    case ExifInterface.ORIENTATION_FLIP_HORIZONTAL: m.postScale(-1, 1); break;
                    case ExifInterface.ORIENTATION_FLIP_VERTICAL: m.postScale(1, -1); break;
                    default: break;
                }
                if (!m.isIdentity()) bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
                // jedna kompresja: jakość 85, obniżana tylko gdy plik byłby za duży dla bazy
                String b64 = null;
                for (int q = 85; q >= 50; q -= 10) {
                    ByteArrayOutputStream bos = new ByteArrayOutputStream();
                    bmp.compress(Bitmap.CompressFormat.JPEG, q, bos);
                    b64 = Base64.encodeToString(bos.toByteArray(), Base64.NO_WRAP);
                    if (b64.length() + 23 < COVER_MAX_CHARS) break;
                }
                js("window.onCover&&onCover('data:image/jpeg;base64," + b64 + "')");
            } catch (Exception e) {
                js("window.onCover&&onCover(null)");
            }
        }).start();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (waitingPermission && pendingApk != null && getPackageManager().canRequestPackageInstalls()) {
            waitingPermission = false;
            installApk(pendingApk);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        web.saveState(outState);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        // Najpierw niech strona zamknie otwarte okno; jeśli nic nie było otwarte – wyjdź.
        web.evaluateJavascript("(window.appBack && window.appBack()) ? 'y' : 'n'", result -> {
            if (result == null || !result.contains("y")) MainActivity.super.onBackPressed();
        });
    }

    /** Funkcje telefonu dostępne dla strony jako window.Android */
    private class Bridge {
        @JavascriptInterface
        public int versionCode() { return BuildConfig.VERSION_CODE; }

        @JavascriptInterface
        public String versionName() { return BuildConfig.VERSION_NAME; }

        @JavascriptInterface
        public void openUrl(String url) {
            if (url != null && url.startsWith("https://")) runOnUiThread(() -> openExternal(url));
        }

        @JavascriptInterface
        public void share(String text) {
            runOnUiThread(() -> {
                Intent i = new Intent(Intent.ACTION_SEND);
                i.setType("text/plain");
                i.putExtra(Intent.EXTRA_TEXT, text);
                startActivity(Intent.createChooser(i, "Udostępnij kod"));
            });
        }

        @JavascriptInterface
        public void copy(String text) {
            runOnUiThread(() -> {
                ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("Planszomat", text));
            });
        }

        /** Kolor pasków systemowych dopasowany do motywu (light = jasne tło, ciemne ikony). */
        @JavascriptInterface
        public void setBars(String hex, boolean light) {
            runOnUiThread(() -> {
                try {
                    int c = Color.parseColor(hex);
                    root.setBackgroundColor(c);
                    web.setBackgroundColor(c);
                    getWindow().setStatusBarColor(c);
                    getWindow().setNavigationBarColor(c);
                    if (Build.VERSION.SDK_INT >= 30) {
                        android.view.WindowInsetsController ic = getWindow().getInsetsController();
                        if (ic != null) {
                            int mask = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                                    | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                            ic.setSystemBarsAppearance(light ? mask : 0, mask);
                        }
                    } else {
                        View d = getWindow().getDecorView();
                        int f = d.getSystemUiVisibility();
                        int mask = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
                        d.setSystemUiVisibility(light ? (f | mask) : (f & ~mask));
                    }
                } catch (Exception ignored) { }
            });
        }

        /** Wybór okładki gry (galeria lub aparat). Wynik trafia do window.onCover(dataUrl | null). */
        @JavascriptInterface
        public void pickCover() { runOnUiThread(MainActivity.this::pickCover); }

        /** Udostępnienie obrazka (PNG w base64) przez systemowe okno „Udostępnij”. */
        @JavascriptInterface
        public void shareImage(String base64, String title) {
            new Thread(() -> {
                try {
                    File dir = new File(getCacheDir(), "shared");
                    //noinspection ResultOfMethodCallIgnored
                    dir.mkdirs();
                    File f = new File(dir, "planszomat.png");
                    try (FileOutputStream out = new FileOutputStream(f)) { out.write(Base64.decode(base64, Base64.DEFAULT)); }
                    Uri uri = androidx.core.content.FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".files", f);
                    runOnUiThread(() -> {
                        Intent i = new Intent(Intent.ACTION_SEND);
                        i.setType("image/png");
                        i.putExtra(Intent.EXTRA_STREAM, uri);
                        if (title != null) i.putExtra(Intent.EXTRA_SUBJECT, title);
                        i.setClipData(ClipData.newRawUri("", uri));
                        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        startActivity(Intent.createChooser(i, "Udostępnij"));
                    });
                } catch (Exception e) {
                    js("window.toast&&toast('Nie udało się udostępnić obrazka')");
                }
            }).start();
        }

        /** Zapis kopii zapasowej do pliku tekstowego. Wynik: window.onFileSaved(true|false). */
        @JavascriptInterface
        public void saveTextFile(String name, String text) { runOnUiThread(() -> MainActivity.this.saveTextFile(name, text)); }

        /** Wczytanie kopii zapasowej z pliku tekstowego. Wynik: window.onTextFile(tekst | null). */
        @JavascriptInterface
        public void openTextFile() { runOnUiThread(MainActivity.this::openTextFile); }

        /** Prośba o zgodę na powiadomienia (Android 13+), by po aktualizacji pokazać „dotknij, aby otworzyć”. */
        @JavascriptInterface
        public void askNotifications() {
            if (Build.VERSION.SDK_INT >= 33) runOnUiThread(() -> {
                if (checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED)
                    requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 7);
            });
        }

        /** Pobiera aktualizację do pamięci aplikacji i uruchamia instalację. Plik znika przy następnym starcie. */
        @JavascriptInterface
        public void downloadUpdate(String url) {
            if (url == null || !url.startsWith("https://")) return;
            new Thread(() -> {
                File dir = updatesDir();
                //noinspection ResultOfMethodCallIgnored
                dir.mkdirs();
                cleanupUpdates();
                File f = new File(dir, "Planszomat-update.apk");
                HttpURLConnection c = null;
                try {
                    URL u = new URL(url);
                    for (int hop = 0; hop < 5; hop++) {   // GitHub przekierowuje do serwera z plikami
                        c = (HttpURLConnection) u.openConnection();
                        c.setInstanceFollowRedirects(false);
                        c.setConnectTimeout(15000); c.setReadTimeout(30000);
                        int code = c.getResponseCode();
                        if (code >= 300 && code < 400) {
                            String loc = c.getHeaderField("Location");
                            c.disconnect();
                            if (loc == null) throw new Exception("redirect");
                            u = new URL(u, loc);
                            if (!"https".equals(u.getProtocol())) throw new Exception("not https");
                            continue;
                        }
                        if (code != 200) throw new Exception("http " + code);
                        break;
                    }
                    long total = c.getContentLengthLong();
                    long done = 0; int lastPct = -1;
                    try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
                        byte[] buf = new byte[64 * 1024]; int n;
                        while ((n = in.read(buf)) > 0) {
                            out.write(buf, 0, n); done += n;
                            if (total > 0) {
                                int pct = (int) (done * 100 / total);
                                if (pct != lastPct && pct < 100) { lastPct = pct; js("window.updProgress&&updProgress(" + pct + ")"); }
                            }
                        }
                    }
                    runOnUiThread(() -> installApk(f));
                } catch (Exception e) {
                    //noinspection ResultOfMethodCallIgnored
                    f.delete();
                    js("window.updProgress&&updProgress(-1)");
                } finally {
                    if (c != null) c.disconnect();
                }
            }).start();
        }

        @JavascriptInterface
        public void vibrate(int ms) {
            try {
                Vibrator vb = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
                if (vb != null) vb.vibrate(VibrationEffect.createOneShot(Math.max(10, Math.min(ms, 200)), VibrationEffect.DEFAULT_AMPLITUDE));
            } catch (Exception ignored) { }
        }
    }
}
