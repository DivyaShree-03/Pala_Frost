package in.pala.v2;

import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.Set;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure Java notification eligibility & deduplication engine matching Pala V2 safety rules.
 * Runs in both Android WorkManager and offline JVM JUnit tests without Android stubs.
 */
public final class NotificationEligibility {
    public static final String SUPPORTED_CHURU_ID = "churu_wmo_42170";
    public static final long MAX_FORECAST_AGE_MS = 12L * 3600L * 1000L;
    public static final long MAX_FUTURE_SKEW_MS = 5L * 60L * 1000L;

    private NotificationEligibility() {}

    public static final class Decision {
        public final boolean eligible;
        public final String reason;
        public final String dedupKey;
        public final String title;
        public final String body;

        private Decision(boolean eligible, String reason, String dedupKey, String title, String body) {
            this.eligible = eligible;
            this.reason = reason;
            this.dedupKey = dedupKey;
            this.title = title;
            this.body = body;
        }

        public static Decision reject(String reason) {
            return new Decision(false, reason, "", "", "");
        }

        public static Decision notify(String reason, String dedupKey, String title, String body) {
            return new Decision(true, reason, dedupKey, title, body);
        }
    }

    public static Decision evaluate(
            String confirmedLocationId,
            boolean notificationsEnabled,
            String lang,
            String rawJsonPayload,
            long nowEpochMs,
            Set<String> alreadyNotifiedKeys) {
        if (!notificationsEnabled) {
            return Decision.reject("notifications_disabled");
        }
        if (!SUPPORTED_CHURU_ID.equals(confirmedLocationId)) {
            return Decision.reject("unsupported_or_unconfirmed_location");
        }
        if (rawJsonPayload == null || rawJsonPayload.trim().isEmpty()) {
            return Decision.reject("empty_payload");
        }

        // Extract fields from the assessment object inside /api/assessment/churu/live response
        String stationId = extractStringField(rawJsonPayload, "station_id");
        String dataMode = extractStringField(rawJsonPayload, "data_mode");
        String state = extractStringField(rawJsonPayload, "state");
        String nightDate = extractStringField(rawJsonPayload, "night_date");
        String nightWindow = extractStringField(rawJsonPayload, "night_window_ist");
        String fetchedAt = extractStringField(rawJsonPayload, "fetched_at_utc");
        boolean crossesThreshold = extractBooleanField(rawJsonPayload, "models_cross_threshold");

        if (!SUPPORTED_CHURU_ID.equals(stationId)) {
            return Decision.reject("station_mismatch");
        }
        if (!"LIVE".equals(dataMode)) {
            return Decision.reject("non_live_data_mode");
        }
        if (nightDate == null || nightDate.isEmpty()) {
            return Decision.reject("missing_night_date");
        }

        long fetchedMs = parseIsoUtcMs(fetchedAt);
        if (fetchedMs < 0L) {
            return Decision.reject("missing_or_invalid_fetched_timestamp");
        }
        if (fetchedMs > nowEpochMs + MAX_FUTURE_SKEW_MS) {
            return Decision.reject("future_fetched_timestamp");
        }
        if ((nowEpochMs - fetchedMs) > MAX_FORECAST_AGE_MS) {
            return Decision.reject("stale_forecast_over_12h");
        }

        boolean isStrongCold = "COLD_SIGNAL_STRONG_AGREEMENT".equals(state);
        boolean isUncertainCold =
                "COLD_SIGNAL_WITH_DISAGREEMENT".equals(state)
                        || "POSSIBLE_COLD_SPLIT_MODELS".equals(state);
        if (!isStrongCold && !isUncertainCold) {
            return Decision.reject("non_cold_or_incomplete_state:" + state);
        }

        String dedupKey = stationId + "|" + nightDate;
        if (alreadyNotifiedKeys != null && alreadyNotifiedKeys.contains(dedupKey)) {
            return Decision.reject("duplicate_night_window");
        }

        boolean hi = "hi".equalsIgnoreCase(lang);
        String windowLabel = (nightWindow != null && !nightWindow.isEmpty()) ? nightWindow : nightDate;
        boolean showUncertainty = isUncertainCold || crossesThreshold;

        String title;
        String body;
        if (hi) {
            title = showUncertainty
                    ? "चूरू: रात में ठंड की संभावना (अनुमान अलग हैं)"
                    : "चूरू: रात में अधिक ठंड का संकेत (<= 5°C)";
            body = windowLabel + " · सूचनात्मक अपडेट (लाइव चेतावनी बंद)। विवरण देखें।";
        } else {
            title = showUncertainty
                    ? "Churu: Cold night possible (forecasts disagree)"
                    : "Churu: Cold night signal (<= 5°C)";
            body = windowLabel + " · Informational update (live warnings disabled). Open Alerts.";
        }
        return Decision.notify("eligible_live_cold", dedupKey, title, body);
    }

    public static Decision buildDebugDemoNotification(String lang) {
        boolean hi = "hi".equalsIgnoreCase(lang);
        if (hi) {
            return Decision.notify(
                    "debug_fixture",
                    "DEBUG_DEMO",
                    "[डिबग उदाहरण] चूरू: ठंडी रात की सूचना (लाइव नहीं)",
                    "यह एक अलग परीक्षण उदाहरण है — लाइव मौसम डेटा नहीं। चेतावनी स्क्रीन खोलने के लिए टैप करें।");
        }
        return Decision.notify(
                "debug_fixture",
                "DEBUG_DEMO",
                "[DEBUG DEMO] Churu: Cold-night fixture (not live data)",
                "Isolated debug fixture only — live weather unaffected. Tap to open Alerts.");
    }

    static long parseIsoUtcMs(String raw) {
        if (raw == null) return -1L;
        String s = raw.trim();
        if (s.isEmpty()) return -1L;
        // Normalize "+00:00" suffix to "Z" and strip subseconds/microseconds cleanly
        if (s.endsWith("+00:00")) {
            s = s.substring(0, s.length() - 6) + "Z";
        }
        if (!s.endsWith("Z")) {
            return -1L;
        }
        String core = s.substring(0, s.length() - 1);
        int dot = core.indexOf('.');
        if (dot >= 0) {
            core = core.substring(0, dot);
        }
        SimpleDateFormat fmt = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
        fmt.setLenient(false);
        fmt.setTimeZone(TimeZone.getTimeZone("UTC"));
        try {
            Date d = fmt.parse(core);
            return d != null ? d.getTime() : -1L;
        } catch (ParseException e) {
            return -1L;
        }
    }

    static String extractStringField(String json, String fieldName) {
        Pattern p = Pattern.compile("\"" + Pattern.quote(fieldName) + "\"\\s*:\\s*\"([^\"]*)\"");
        Matcher m = p.matcher(json);
        return m.find() ? m.group(1) : null;
    }

    static boolean extractBooleanField(String json, String fieldName) {
        Pattern p = Pattern.compile("\"" + Pattern.quote(fieldName) + "\"\\s*:\\s*(true|false)");
        Matcher m = p.matcher(json);
        return m.find() && "true".equals(m.group(1));
    }
}
