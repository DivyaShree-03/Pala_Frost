import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core';
import type { Lang } from './i18n';

export interface AlertsPluginStatus {
  enabled: boolean;
  permissionGranted: boolean;
  permissionDenied: boolean;
  confirmedLocationId: string;
  selectedLang: string;
  lastCheckMs: number;
  lastStatus: string;
  hasPendingOpenAlerts: boolean;
}

interface PalaAlertsPlugin {
  getStatus(): Promise<AlertsPluginStatus>;
  setEnabled(opts: { enabled: boolean }): Promise<AlertsPluginStatus>;
  syncPreferences(opts: {
    confirmedLocationId: string;
    selectedLang: Lang;
    apiBaseUrl: string;
  }): Promise<AlertsPluginStatus>;
  consumePendingOpenAlerts(): Promise<{ openAlerts: boolean }>;
  addListener(
    eventName: 'openAlerts',
    listenerFunc: (data: { openAlerts: boolean }) => void
  ): Promise<PluginListenerHandle>;
}

const PalaAlerts = registerPlugin<PalaAlertsPlugin>('PalaAlerts');

export function isNativeAlertsSupported(): boolean {
  return Capacitor.isNativePlatform();
}

export async function getBackgroundAlertsStatus(): Promise<AlertsPluginStatus | null> {
  if (!Capacitor.isNativePlatform()) return null;
  try {
    return await PalaAlerts.getStatus();
  } catch {
    return null;
  }
}

export async function setBackgroundAlertsEnabled(enabled: boolean): Promise<AlertsPluginStatus | null> {
  if (!Capacitor.isNativePlatform()) return null;
  try {
    return await PalaAlerts.setEnabled({ enabled });
  } catch {
    return null;
  }
}

export async function syncBackgroundAlertPreferences(
  confirmedLocationId: string,
  selectedLang: Lang,
  apiBaseUrl: string
): Promise<void> {
  if (!Capacitor.isNativePlatform()) return;
  try {
    await PalaAlerts.syncPreferences({
      confirmedLocationId,
      selectedLang,
      apiBaseUrl,
    });
  } catch {
    // Ignore on non-native / unavailable plugin cleanly.
  }
}

export async function consumePendingOpenAlertsFlag(): Promise<boolean> {
  if (!Capacitor.isNativePlatform()) return false;
  try {
    const res = await PalaAlerts.consumePendingOpenAlerts();
    return Boolean(res.openAlerts);
  } catch {
    return false;
  }
}

export async function subscribeOpenAlerts(cb: () => void): Promise<PluginListenerHandle | null> {
  if (!Capacitor.isNativePlatform()) return null;
  try {
    return await PalaAlerts.addListener('openAlerts', (data) => {
      if (data?.openAlerts) cb();
    });
  } catch {
    return null;
  }
}
