package in.pala.v2;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.NonNull;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

/**
 * Constrained background WorkManager task checking Churu live persisted assessments.
 * Never requests GPS, never triggers upstream open-meteo directly, and respects opt-in & deduplication.
 */
public class ColdWeatherWorker extends Worker {
    public static final String PREFS_NAME = "pala_v2_prefs";
    public static final String KEY_ENABLED = "notifications_enabled";
    public static final String KEY_LOCATION_ID = "confirmed_location_id";
    public static final String KEY_LANG = "selected_lang";
    public static final String KEY_API_URL = "api_base_url";
    public static final String KEY_NOTIFIED_SET = "notified_keys";
    public static final String KEY_LAST_CHECK_MS = "last_worker_check_ms";
    public static final String KEY_LAST_STATUS = "last_worker_status";

    public ColdWeatherWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        Context ctx = getApplicationContext();
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        boolean enabled = prefs.getBoolean(KEY_ENABLED, false);
        String locationId = prefs.getString(KEY_LOCATION_ID, "");
        String lang = prefs.getString(KEY_LANG, "en");
        String apiBase = prefs.getString(KEY_API_URL, "");

        if (!enabled || !NotificationEligibility.SUPPORTED_CHURU_ID.equals(locationId)) {
            prefs.edit()
                    .putLong(KEY_LAST_CHECK_MS, System.currentTimeMillis())
                    .putString(KEY_LAST_STATUS, "skipped_ineligible_location_or_disabled")
                    .apply();
            return Result.success();
        }
        if (apiBase == null || apiBase.trim().isEmpty()) {
            return Result.success();
        }

        HttpURLConnection conn = null;
        try {
            String endpoint = apiBase.replaceAll("/+$", "") + "/api/assessment/churu/live";
            URL url = new URL(endpoint);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(8000);
            conn.setRequestProperty("Accept", "application/json");
            int code = conn.getResponseCode();
            if (code != 200) {
                prefs.edit()
                        .putLong(KEY_LAST_CHECK_MS, System.currentTimeMillis())
                        .putString(KEY_LAST_STATUS, "http_" + code)
                        .apply();
                return Result.retry();
            }

            StringBuilder sb = new StringBuilder();
            try (BufferedReader br = new BufferedReader(
                    new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line);
                }
            }
            String body = sb.toString();

            Set<String> existingSet = prefs.getStringSet(KEY_NOTIFIED_SET, new HashSet<>());
            Set<String> notifiedCopy = new HashSet<>(existingSet);
            long nowMs = System.currentTimeMillis();

            NotificationEligibility.Decision decision = NotificationEligibility.evaluate(
                    locationId, true, lang, body, nowMs, notifiedCopy);

            if (decision.eligible) {
                boolean shown = PalaNotificationHelper.showNotification(
                        ctx, decision.title, decision.body, false);
                if (shown) {
                    notifiedCopy.add(decision.dedupKey);
                    prefs.edit()
                            .putStringSet(KEY_NOTIFIED_SET, notifiedCopy)
                            .putLong(KEY_LAST_CHECK_MS, nowMs)
                            .putString(KEY_LAST_STATUS, "notified:" + decision.dedupKey)
                            .apply();
                } else {
                    prefs.edit()
                            .putLong(KEY_LAST_CHECK_MS, nowMs)
                            .putString(KEY_LAST_STATUS, "permission_missing")
                            .apply();
                }
            } else {
                prefs.edit()
                        .putLong(KEY_LAST_CHECK_MS, nowMs)
                        .putString(KEY_LAST_STATUS, "suppressed:" + decision.reason)
                        .apply();
            }
            return Result.success();
        } catch (Exception exc) {
            prefs.edit()
                    .putLong(KEY_LAST_CHECK_MS, System.currentTimeMillis())
                    .putString(KEY_LAST_STATUS, "offline_or_network_error")
                    .apply();
            return Result.retry();
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }
}
