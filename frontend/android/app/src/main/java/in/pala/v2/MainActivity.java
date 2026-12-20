package in.pala.v2;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.os.Bundle;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private static final String EXTRA_DEBUG_COLD_DEMO = "debug_cold_demo";

    private void handleActionIntent(Intent intent) {
        if (intent == null) return;
        if (intent.getBooleanExtra(PalaNotificationHelper.EXTRA_OPEN_ALERTS, false)) {
            intent.removeExtra(PalaNotificationHelper.EXTRA_OPEN_ALERTS);
            PalaAlertsPlugin.markPendingOpenAlerts();
        }
        boolean isDebuggable = (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        if (isDebuggable && intent.getBooleanExtra(EXTRA_DEBUG_COLD_DEMO, false)) {
            intent.removeExtra(EXTRA_DEBUG_COLD_DEMO);
            SharedPreferences prefs = getSharedPreferences(ColdWeatherWorker.PREFS_NAME, Context.MODE_PRIVATE);
            String lang = prefs.getString(ColdWeatherWorker.KEY_LANG, "en");
            NotificationEligibility.Decision demo = NotificationEligibility.buildDebugDemoNotification(lang);
            PalaNotificationHelper.showNotification(this, demo.title, demo.body, true);
        }
    }

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(PalaTtsPlugin.class);
        registerPlugin(PalaLocationPlugin.class);
        registerPlugin(PalaAlertsPlugin.class);
        super.onCreate(savedInstanceState);
        handleActionIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleActionIntent(intent);
    }
}
