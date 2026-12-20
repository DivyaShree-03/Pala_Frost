import { Capacitor, registerPlugin } from '@capacitor/core';

interface PalaLocationNative {
  getCurrentLocation(): Promise<{
    ok: boolean;
    latitude?: number;
    longitude?: number;
    accuracy_m?: number;
    reason?: 'permission_denied' | 'gps_disabled' | 'timeout' | 'unavailable';
  }>;
}

const PalaLocation = registerPlugin<PalaLocationNative>('PalaLocation');

export type GpsAcquireOutcome =
  | {
      ok: true;
      latitude: number;
      longitude: number;
      accuracy_m: number;
    }
  | {
      ok: false;
      reason: 'permission_denied' | 'gps_disabled' | 'timeout' | 'unavailable' | 'unsupported';
    };

export async function acquireDeviceLocation(): Promise<GpsAcquireOutcome> {
  if (Capacitor.isNativePlatform()) {
    try {
      const res = await PalaLocation.getCurrentLocation();
      if (
        res.ok &&
        typeof res.latitude === 'number' &&
        typeof res.longitude === 'number' &&
        typeof res.accuracy_m === 'number'
      ) {
        return {
          ok: true,
          latitude: res.latitude,
          longitude: res.longitude,
          accuracy_m: res.accuracy_m,
        };
      }
      return {
        ok: false,
        reason: res.reason ?? 'unavailable',
      };
    } catch {
      return { ok: false, reason: 'unavailable' };
    }
  }

  if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
    return { ok: false, reason: 'unsupported' };
  }

  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        resolve({
          ok: true,
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy_m: pos.coords.accuracy,
        });
      },
      (err) => {
        if (err.code === err.PERMISSION_DENIED) {
          resolve({ ok: false, reason: 'permission_denied' });
        } else if (err.code === err.TIMEOUT) {
          resolve({ ok: false, reason: 'timeout' });
        } else {
          resolve({ ok: false, reason: 'unavailable' });
        }
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
    );
  });
}
