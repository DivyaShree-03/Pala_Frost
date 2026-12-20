package in.pala.v2;

import org.junit.Test;

import java.util.HashSet;
import java.util.Set;

import static org.junit.Assert.*;

public class NotificationEligibilityTest {
    private static final long NOW_MS = 1797765000000L; // 2026-12-20T11:10:00Z approx via parseIsoUtcMs
    private static final String FRESH_TS = "2026-12-20T10:00:00Z";
    private static final String STALE_TS = "2026-12-19T20:00:00Z"; // > 12h before 2026-12-20T10:30:00Z

    private static long fixedNowMs() {
        return NotificationEligibility.parseIsoUtcMs("2026-12-20T10:30:00Z");
    }

    private static String buildPayload(String stationId, String mode, String state, String fetchedAt, boolean crosses) {
        return "{\"assessment\":{"
                + "\"station_id\":\"" + stationId + "\","
                + "\"data_mode\":\"" + mode + "\","
                + "\"state\":\"" + state + "\","
                + "\"night_date\":\"2026-12-21\","
                + "\"night_window_ist\":\"2026-12-20 18:00 IST – 2026-12-21 08:00 IST\","
                + "\"fetched_at_utc\":\"" + fetchedAt + "\","
                + "\"models_cross_threshold\":" + crosses
                + "}}";
    }

    @Test
    public void notifiesForFreshLiveChuruColdAndDeduplicatesRepeatedChecks() {
        long now = fixedNowMs();
        Set<String> notified = new HashSet<>();
        String payload = buildPayload("churu_wmo_42170", "LIVE", "COLD_SIGNAL_WITH_DISAGREEMENT", FRESH_TS, true);

        NotificationEligibility.Decision d1 = NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en", payload, now, notified);
        assertTrue(d1.eligible);
        assertTrue(d1.title.contains("forecasts disagree"));
        assertTrue(d1.body.contains("Informational update"));

        // Deduplicate same location + forecast window
        notified.add(d1.dedupKey);
        NotificationEligibility.Decision d2 = NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en", payload, now + 60000L, notified);
        assertFalse(d2.eligible);
        assertEquals("duplicate_night_window", d2.reason);
    }

    @Test
    public void hindiLocalizationAndStrongColdPreserved() {
        long now = fixedNowMs();
        String payload = buildPayload("churu_wmo_42170", "LIVE", "COLD_SIGNAL_STRONG_AGREEMENT", FRESH_TS, false);
        NotificationEligibility.Decision d = NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "hi", payload, now, new HashSet<>());
        assertTrue(d.eligible);
        assertTrue(d.title.contains("चूरू"));
        assertTrue(d.body.contains("सूचनात्मक अपडेट"));
    }

    @Test
    public void rejectsWarmStaleIncompleteReplayTestAndOtherLocations() {
        long now = fixedNowMs();
        Set<String> empty = new HashSet<>();

        // Warm no-cold assessment must NEVER notify
        assertFalse(NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "LIVE", "NO_COLD_SIGNAL_ABOVE_5C", FRESH_TS, false),
                now, empty).eligible);

        // Incomplete forecast must NEVER notify
        assertFalse(NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "LIVE", "INCOMPLETE_OR_STALE_FORECAST", FRESH_TS, false),
                now, empty).eligible);

        // Stale > 12h must NEVER notify
        assertFalse(NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "LIVE", "COLD_SIGNAL_STRONG_AGREEMENT", STALE_TS, false),
                now, empty).eligible);

        // REPLAY / TEST modes must NEVER notify
        assertFalse(NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "REPLAY", "COLD_SIGNAL_STRONG_AGREEMENT", FRESH_TS, false),
                now, empty).eligible);
        assertFalse(NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "TEST", "COLD_SIGNAL_STRONG_AGREEMENT", FRESH_TS, false),
                now, empty).eligible);

        // Location changed to unsupported town or cleared must NEVER publish Churu alert
        String churuCold = buildPayload("churu_wmo_42170", "LIVE", "COLD_SIGNAL_STRONG_AGREEMENT", FRESH_TS, false);
        assertFalse(NotificationEligibility.evaluate("harsawa_bara_sikar_demo", true, "en", churuCold, now, empty).eligible);
        assertFalse(NotificationEligibility.evaluate("", true, "en", churuCold, now, empty).eligible);

        // Opt-out must NEVER notify
        assertFalse(NotificationEligibility.evaluate("churu_wmo_42170", false, "en", churuCold, now, empty).eligible);
    }

    @Test
    public void earlierWarmAssessmentDoesNotSuppressSubsequentColdSignal() {
        long now = fixedNowMs();
        Set<String> notified = new HashSet<>();
        NotificationEligibility.Decision morningWarm = NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "LIVE", "NO_COLD_SIGNAL_ABOVE_5C", FRESH_TS, false),
                now, notified);
        assertFalse(morningWarm.eligible);
        assertTrue(notified.isEmpty());

        NotificationEligibility.Decision eveningCold = NotificationEligibility.evaluate(
                "churu_wmo_42170", true, "en",
                buildPayload("churu_wmo_42170", "LIVE", "COLD_SIGNAL_WITH_DISAGREEMENT", "2026-12-20T11:00:00Z", true),
                NotificationEligibility.parseIsoUtcMs("2026-12-20T11:05:00Z"),
                notified);
        assertTrue(eveningCold.eligible);
    }
}
