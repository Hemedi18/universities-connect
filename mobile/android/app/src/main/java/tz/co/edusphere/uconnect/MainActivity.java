package tz.co.edusphere.uconnect;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.List;
import io.flutter.embedding.android.FlutterActivity;
import io.flutter.embedding.engine.FlutterEngine;
import io.flutter.plugin.common.MethodChannel;

public class MainActivity extends FlutterActivity {
    private static final int PHOTO = 103;
    private MethodChannel.Result picker;

    @Override public void configureFlutterEngine(FlutterEngine engine) {
        super.configureFlutterEngine(engine);
        SharedPreferences prefs = getSharedPreferences("uc_login", MODE_PRIVATE);
        new MethodChannel(engine.getDartExecutor().getBinaryMessenger(),
            "tz.co.edusphere.uconnect/device").setMethodCallHandler((call, result) -> {
            switch (call.method) {
                case "load":
                    result.success(prefs.getString((String) call.arguments, null));
                    break;
                case "store":
                    List<?> values = (List<?>) call.arguments;
                    prefs.edit().putString((String) values.get(0), (String) values.get(1)).apply();
                    result.success(null);
                    break;
                case "open":
                    Uri uri = Uri.parse((String) call.arguments);
                    boolean phone = "tel".equals(uri.getScheme());
                    if (!phone && !"https".equals(uri.getScheme())) {
                        result.success(false);
                        break;
                    }
                    try {
                        startActivity(new Intent(phone ? Intent.ACTION_DIAL : Intent.ACTION_VIEW, uri));
                        result.success(true);
                    } catch (ActivityNotFoundException e) {
                        result.success(false);
                    }
                    break;
                case "photo":
                    if (picker != null) { result.success(null); break; }
                    picker = result;
                    Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);
                    pick.setType("image/*");
                    pick.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"image/png", "image/jpeg", "image/webp"});
                    try {
                        startActivityForResult(pick, PHOTO);
                    } catch (ActivityNotFoundException e) {
                        picker = null;
                        result.error("picker", "Picha hazipatikani.", null);
                    }
                    break;
                default: result.notImplemented();
            }
        });
    }

    @Override protected void onActivityResult(int request, int status, Intent intent) {
        super.onActivityResult(request, status, intent);
        if (request != PHOTO || picker == null) return;
        MethodChannel.Result result = picker;
        picker = null;
        if (status != RESULT_OK || intent == null || intent.getData() == null) {
            result.success(null);
            return;
        }
        Uri uri = intent.getData();
        new Thread(() -> {
            try (InputStream stream = getContentResolver().openInputStream(uri);
                 ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
                byte[] chunk = new byte[16384];
                int n;
                while ((n = stream.read(chunk)) != -1) {
                    if (bytes.size() + n > 8388608) {
                        runOnUiThread(() -> result.error("size", "Picha isizidi MB 8.", null));
                        return;
                    }
                    bytes.write(chunk, 0, n);
                }
                byte[] data = bytes.toByteArray();
                runOnUiThread(() -> result.success(data));
            } catch (Exception e) {
                runOnUiThread(() -> result.error("read", "Imeshindikana kusoma picha.", null));
            }
        }, "selected-photo").start();
    }
}
