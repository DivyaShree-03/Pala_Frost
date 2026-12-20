package in.pala.v2;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.os.Build;

import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.ExistingWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

import java.util.concurrent.TimeUnit;

@CapacitorPlugin(
        name = "PalaAlerts",
        permissions = {
                @Permission(
                        alias = "notifications",
                        strings = {"android.permission.POST_NOTIFICATIONS"}
                )
        }
)
public class PalaAlertsPlugin extends Plugin {
    private static final String PERIODIC_WORK_NAME = "pala_cold_periodic";
    private static final String IMMEDIATE_WORK_NAME = "pala_cold_immediate";
    private static volatile boolean pendingOpenAlerts = false;
    private static volatile PalaAlertsPlugin activeInstance = null;

    @Override
    public void load() {
        activeInstance = this;
    }

    public static void markPendingOpenAlerts() {
        pendingOpenAlerts = true;
        PalaAlertsPlugin inst = activeInstance;
        if (inst != null) {
            JSObject data = new JSObject();
            data.put("openAlerts", true);
            inst.notifyListeners("openAlerts", data);
        }
    }

    private SharedPreferences getPrefs() {
        return getContext().getSharedPreferences(ColdWeatherWorker.PREFS_NAME, Context.MODE_PRIVATE);
    }

    private void scheduleWorkers(boolean triggerImmediate) {
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build();

        // Conservative 8-hour polling aligned with AWS 00:30 / 08:30 / 16:30 IST schedule
        PeriodicWorkRequest periodic = new PeriodicWorkRequest.Builder(
                ColdWeatherWorker.class, 8, TimeUnit.HOURS)
                .setConstraints(constraints)
                .build();

        WorkManager wm = WorkManager.getInstance(getContext());
        wm.enqueueUniquePeriodicWork(
                PERIODIC_WORK_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                periodic);

        if (triggerImmediate) {
            OneTimeWorkRequest immediate = new OneTimeWorkRequest.Builder(ColdWeatherWorker.class)
                    .setConstraints(constraints)
                    .build();
            wm.enqueueUniqueWork(
                    IMMEDIATE_WORK_NAME,
                    ExistingWorkPolicy.REPLACE,
                    immediate);
        }
    }

    private void cancelWorkers() {
        WorkManager wm = WorkManager.getInstance(getContext());
        wm.cancelUniqueWork(PERIODIC_WORK_NAME);
        wm.cancelUniqueWork(IMMEDIATE_WORK_NAME);
    }

    private JSObject buildStatusPayload(boolean permissionDenied) {
        SharedPreferences prefs = getPrefs();
        JSObject ret = new JSObject();
        boolean enabled = prefs.getBoolean(ColdWeatherWorker.KEY_ENABLED, false);
        boolean permGranted = PalaNotificationHelper.hasPostPermission(getContext());
        ret.put("enabled", enabled && permGranted);
        ret.put("permissionGranted", permGranted);
        ret.put("permissionDenied", permissionDenied);
        ret.put("confirmedLocationId", prefs.getString(ColdWeatherWorker.KEY_LOCATION_ID, ""));
        ret.put("selectedLang", prefs.getString(ColdWeatherWorker.KEY_LANG, "en"));
        ret.put("lastCheckMs", prefs.getLong(ColdWeatherWorker.KEY_LAST_CHECK_MS, 0L));
        ret.put("lastStatus", prefs.getString(ColdWeatherWorker.KEY_LAST_STATUS, ""));
        ret.put("hasPendingOpenAlerts", pendingOpenAlerts);
        return ret;
    }

    @PluginMethod
    public void getStatus(PluginCall call) {
        call.resolve(buildStatusPayload(false));
    }

    @PluginMethod
    public void syncPreferences(PluginCall call) {
        String locId = call.getString("confirmedLocationId", "");
        String lang = call.getString("selectedLang", "en");
        String apiUrl = call.getString("apiBaseUrl", "");
        SharedPreferences prefs = getPrefs();
        prefs.edit()
                .putString(ColdWeatherWorker.KEY_LOCATION_ID, locId != null ? locId : "")
                .putString(ColdWeatherWorker.KEY_LANG, "hi".equals(lang) ? "hi" : "en")
                .putString(ColdWeatherWorker.KEY_API_URL, apiUrl != null ? apiUrl : "")
                .apply();
        if (prefs.getBoolean(ColdWeatherWorker.KEY_ENABLED, false)
                && NotificationEligibility.SUPPORTED_CHURU_ID.equals(locId)
                && PalaNotificationHelper.hasPostPermission(getContext())) {
            scheduleWorkers(false);
        }
        call.resolve(buildStatusPayload(false));
    }

    @PluginMethod
    public void setEnabled(PluginCall call) {
        boolean wantEnable = Boolean.TRUE.equals(call.getBoolean("enabled", false));
        SharedPreferences prefs = getPrefs();
        if (!wantEnable) {
            prefs.edit().putBoolean(ColdWeatherWorker.KEY_ENABLED, false).apply();
            cancelWorkers();
            call.resolve(buildStatusPayload(false));
            return;
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && getPermissionState("notifications") != PermissionState.GRANTED) {
            requestPermissionForAlias("notifications", call, "notificationsPermissionCallback");
            return;
        }

        if (!PalaNotificationHelper.hasPostPermission(getContext())) {
            prefs.edit().putBoolean(ColdWeatherWorker.KEY_ENABLED, false).apply();
            call.resolve(buildStatusPayload(true));
            return;
        }

        prefs.edit().putBoolean(ColdWeatherWorker.KEY_ENABLED, true).apply();
        String locId = prefs.getString(ColdWeatherWorker.KEY_LOCATION_ID, "");
        scheduleWorkers(NotificationEligibility.SUPPORTED_CHURU_ID.equals(locId));
        call.resolve(buildStatusPayload(false));
    }

    @PermissionCallback
    private void notificationsPermissionCallback(PluginCall call) {
        boolean granted = (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU)
                || getPermissionState("notifications") == PermissionState.GRANTED;
        SharedPreferences prefs = getPrefs();
        if (!granted || !PalaNotificationHelper.hasPostPermission(getContext())) {
            prefs.edit().putBoolean(ColdWeatherWorker.KEY_ENABLED, false).apply();
            cancelWorkers();
            call.resolve(buildStatusPayload(true));
            return;
        }
        prefs.edit().putBoolean(ColdWeatherWorker.KEY_ENABLED, true).apply();
        String locId = prefs.getString(ColdWeatherWorker.KEY_LOCATION_ID, "");
        scheduleWorkers(NotificationEligibility.SUPPORTED_CHURU_ID.equals(locId));
        call.resolve(buildStatusPayload(false));
    }

    @PluginMethod
    public void consumePendingOpenAlerts(PluginCall call) {
        boolean had = pendingOpenAlerts;
        pendingOpenAlerts = false;
        JSObject ret = new JSObject();
        ret.put("openAlerts", had);
        call.resolve(ret);
    }

    @PluginMethod
    public void triggerDebugColdDemo(PluginCall call) {
        boolean isDebuggable = (getContext().getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        if (!isDebuggable) {
            call.reject("Debug demo is disabled in release builds.");
            return;
        }
        SharedPreferences prefs = getPrefs();
        String lang = prefs.getString(ColdWeatherWorker.KEY_LANG, "en");
        NotificationEligibility.Decision demo = NotificationEligibility.buildDebugDemoNotification(lang);
        boolean shown = PalaNotificationHelper.showNotification(
                getContext(), demo.title, demo.body, true);
        JSObject ret = new JSObject();
        ret.put("shown", shown);
        call.resolve(ret);
    }
}
