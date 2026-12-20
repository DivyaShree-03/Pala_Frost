package in.pala.v2;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.Context;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import java.util.concurrent.atomic.AtomicBoolean;

@CapacitorPlugin(
    name = "PalaLocation",
    permissions = {
        @Permission(
            alias = "location",
            strings = {
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION
            }
        )
    }
)
public class PalaLocationPlugin extends Plugin {
    private static final long GPS_TIMEOUT_MS = 8000L;

    @PluginMethod
    public void getCurrentLocation(PluginCall call) {
        if (getPermissionState("location") != PermissionState.GRANTED) {
            requestPermissionForAlias("location", call, "locationPermissionCallback");
            return;
        }
        fetchDeviceFix(call);
    }

    @PermissionCallback
    private void locationPermissionCallback(PluginCall call) {
        if (getPermissionState("location") != PermissionState.GRANTED) {
            JSObject ret = new JSObject();
            ret.put("ok", false);
            ret.put("reason", "permission_denied");
            call.resolve(ret);
            return;
        }
        fetchDeviceFix(call);
    }

    @SuppressLint("MissingPermission")
    private void fetchDeviceFix(PluginCall call) {
        LocationManager lm = (LocationManager) getContext().getSystemService(Context.LOCATION_SERVICE);
        if (lm == null) {
            resolveError(call, "unavailable");
            return;
        }
        boolean gpsEnabled = false;
        boolean netEnabled = false;
        try {
            gpsEnabled = lm.isProviderEnabled(LocationManager.GPS_PROVIDER);
        } catch (Exception ignored) {
        }
        try {
            netEnabled = lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER);
        } catch (Exception ignored) {
        }
        if (!gpsEnabled && !netEnabled) {
            resolveError(call, "gps_disabled");
            return;
        }

        String provider = gpsEnabled ? LocationManager.GPS_PROVIDER : LocationManager.NETWORK_PROVIDER;
        Handler mainHandler = new Handler(Looper.getMainLooper());
        AtomicBoolean settled = new AtomicBoolean(false);

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            CancellationSignal cancelSignal = new CancellationSignal();
            Runnable timeoutTask = () -> {
                if (settled.compareAndSet(false, true)) {
                    cancelSignal.cancel();
                    Location last = getFreshLastKnown(lm);
                    if (last != null) {
                        resolveLocation(call, last);
                    } else {
                        resolveError(call, "timeout");
                    }
                }
            };
            mainHandler.postDelayed(timeoutTask, GPS_TIMEOUT_MS);
            lm.getCurrentLocation(
                provider,
                cancelSignal,
                getContext().getMainExecutor(),
                location -> {
                    if (settled.compareAndSet(false, true)) {
                        mainHandler.removeCallbacks(timeoutTask);
                        if (location != null) {
                            resolveLocation(call, location);
                        } else {
                            Location last = getFreshLastKnown(lm);
                            if (last != null) {
                                resolveLocation(call, last);
                            } else {
                                resolveError(call, "unavailable");
                            }
                        }
                    }
                }
            );
            return;
        }

        // Fallback for Android < 11
        LocationListener listener = new LocationListener() {
            @Override
            public void onLocationChanged(Location location) {
                if (settled.compareAndSet(false, true)) {
                    lm.removeUpdates(this);
                    resolveLocation(call, location);
                }
            }

            @Override
            public void onStatusChanged(String p, int s, Bundle extras) {}

            @Override
            public void onProviderEnabled(String p) {}

            @Override
            public void onProviderDisabled(String p) {}
        };
        Runnable timeoutTask = () -> {
            if (settled.compareAndSet(false, true)) {
                lm.removeUpdates(listener);
                Location last = getFreshLastKnown(lm);
                if (last != null) {
                    resolveLocation(call, last);
                } else {
                    resolveError(call, "timeout");
                }
            }
        };
        mainHandler.postDelayed(timeoutTask, GPS_TIMEOUT_MS);
        lm.requestLocationUpdates(provider, 0L, 0f, listener, Looper.getMainLooper());
    }

    @SuppressLint("MissingPermission")
    private Location getFreshLastKnown(LocationManager lm) {
        long maxAgeMs = 120_000L;
        long now = System.currentTimeMillis();
        for (String p : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}) {
            try {
                Location loc = lm.getLastKnownLocation(p);
                if (loc != null && (now - loc.getTime()) <= maxAgeMs) {
                    return loc;
                }
            } catch (Exception ignored) {
            }
        }
        return null;
    }

    private void resolveLocation(PluginCall call, Location loc) {
        JSObject ret = new JSObject();
        ret.put("ok", true);
        ret.put("latitude", loc.getLatitude());
        ret.put("longitude", loc.getLongitude());
        ret.put("accuracy_m", loc.hasAccuracy() ? (double) loc.getAccuracy() : 9999.0);
        call.resolve(ret);
    }

    private void resolveError(PluginCall call, String reason) {
        JSObject ret = new JSObject();
        ret.put("ok", false);
        ret.put("reason", reason);
        call.resolve(ret);
    }
}
