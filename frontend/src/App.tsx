import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchJsonWithTimeout, RequestTimeoutError } from './api';
import { BottomNav, type PrimaryTab } from './components/BottomNav';
import {
  LocationHeroIllustration,
  MustardCropIllustration,
  StationMapCard,
} from './components/RegionIllustration';
import { ResearchView, type InsightsResponse } from './components/ResearchView';
import { getApiBaseUrl } from './config';
import { CHURU_INSIGHTS_FALLBACK } from './data/churuInsightsFallback';
import { PILOT_LOCATIONS_FALLBACK, type PilotLocation } from './data/pilotLocations';
import {
  COPY,
  localizeCropName,
  localizeDistrictName,
  localizeLocationName,
  stateHeadline,
  stateNextStep,
  type Lang,
} from './i18n';
import { acquireDeviceLocation } from './location';
import {
  consumePendingOpenAlertsFlag,
  getBackgroundAlertsStatus,
  setBackgroundAlertsEnabled,
  subscribeOpenAlerts,
  syncBackgroundAlertPreferences,
} from './notifications';
import { speakAssessment, stopSpeaking } from './tts';

interface GpsCheckResult {
  status: 'SUGGEST_CHURU' | 'POOR_ACCURACY' | 'UNSUPPORTED_AREA' | 'INVALID_COORDINATES';
  requires_confirmation: boolean;
  message_en: string;
  message_hi: string;
}

interface GpsWeatherResponse {
  gps: GpsCheckResult;
  area_label: string;
  assessment_available: boolean;
  weather: {
    current_temperature_c: number | null;
    tonight_min_c: number | null;
    fetched_at_utc: string;
  } | null;
  weather_error: string | null;
}

interface PilotWeatherResponse {
  location_id: string;
  location_name: string;
  district: string;
  night_date: string;
  assessment_available: boolean;
  current_temperature_c: number | null;
  tonight_min_c: number | null;
  fetched_at_utc: string;
}

interface AssessmentPayload {
  station_id: string;
  station_name: string;
  night_date: string;
  state: string;
  cold_signal: string;
  models_cross_threshold: boolean;
  ecmwf_full_window_min_c: number | null;
  fetched_at_utc: string | null;
}

interface ChuruLiveBundle {
  assessment: AssessmentPayload;
  current_temperature_c: number | null;
}

interface InAppAlert {
  alert_id: string;
  location_id: string;
  location_name: string;
  assessment_state: string;
  night_window_ist: string;
  created_at_utc: string;
  is_read: boolean;
  data_mode: 'LIVE' | 'REPLAY' | 'TEST';
  actionable: boolean;
  headline: string;
}

interface MarketRecord {
  crop: string;
  mandi: string;
  district: string;
  variety: string;
  grade: string;
  modal_price: number;
  unit: string;
  reported_date: string;
  source: string;
  is_highest_comparable: boolean;
}

interface HighestComparableNote {
  crop: string;
  variety: string;
  grade: string;
  reported_date: string;
  mandi: string;
  modal_price: number;
  unit: string;
  compared_markets_count: number;
}

interface MarketResponse {
  official_url: string;
  status: string;
  reason_code?: string;
  api_key_configured?: boolean;
  scope: string;
  requested_district: string | null;
  checked_at_utc: string;
  prices_retrieved: boolean;
  records: MarketRecord[];
  highest_comparable: HighestComparableNote | null;
  message_en: string;
  message_hi: string;
}

type ConfirmedLocation =
  | { kind: 'pilot'; locationId: string }
  | {
      kind: 'gps_outside';
      areaLabel: string;
      currentTempC: number | null;
      tonightMinC: number | null;
      fetchedAtUtc: string | null;
    };

function loadAlertReadMap(): Record<string, boolean> {
  try {
    const raw = window.localStorage.getItem('pala.v2.alert_read_map');
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, boolean>) : {};
  } catch {
    return {};
  }
}

function saveAlertReadMap(next: Record<string, boolean>): void {
  try {
    window.localStorage.setItem('pala.v2.alert_read_map', JSON.stringify(next));
  } catch {
    // Ignore storage quota / private mode failures safely.
  }
}

function loadSavedLang(): Lang {
  try {
    const raw = window.localStorage.getItem('pala.v2.lang');
    return raw === 'hi' ? 'hi' : 'en';
  } catch {
    return 'en';
  }
}

function loadSavedLocation(): ConfirmedLocation | null {
  try {
    const raw = window.localStorage.getItem('pala.v2.confirmed_location');
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== 'object') return null;
    const obj = parsed as Record<string, unknown>;
    if (obj.kind === 'pilot' && typeof obj.locationId === 'string' && obj.locationId) {
      return { kind: 'pilot', locationId: obj.locationId };
    }
    if (obj.kind === 'gps_outside' && typeof obj.areaLabel === 'string') {
      return {
        kind: 'gps_outside',
        areaLabel: obj.areaLabel,
        currentTempC: typeof obj.currentTempC === 'number' ? obj.currentTempC : null,
        tonightMinC: typeof obj.tonightMinC === 'number' ? obj.tonightMinC : null,
        fetchedAtUtc: typeof obj.fetchedAtUtc === 'string' ? obj.fetchedAtUtc : null,
      };
    }
    return null;
  } catch {
    return null;
  }
}

function savePrivateLocation(loc: ConfirmedLocation | null): void {
  try {
    if (!loc) {
      window.localStorage.removeItem('pala.v2.confirmed_location');
    } else {
      window.localStorage.setItem('pala.v2.confirmed_location', JSON.stringify(loc));
    }
  } catch {
    // Ignore storage errors cleanly.
  }
}

function formatTimeShort(iso: string | null): string {
  if (!iso) return '--';
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return iso;
  }
}

function formatInrPrice(modalPrice: number, unit: string, lang: Lang): string {
  const formatted = new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: Number.isInteger(modalPrice) ? 0 : 2,
  }).format(modalPrice);
  const lowUnit = unit.toLowerCase();
  if (lowUnit.includes('quintal')) {
    return `₹${formatted}/${COPY[lang].marketUnitQuintal}`;
  }
  return `₹${formatted}/${unit}`;
}

export default function App() {
  const apiBaseUrl = getApiBaseUrl();
  const [lang, setLang] = useState<Lang>(() => loadSavedLang());
  const [activeTab, setActiveTab] = useState<PrimaryTab>('home');
  const [showAlerts, setShowAlerts] = useState<boolean>(false);

  const [locations, setLocations] = useState<PilotLocation[]>(PILOT_LOCATIONS_FALLBACK);
  const locationsSyncedRef = useRef<boolean>(false);
  const [confirmedLocation, setConfirmedLocation] = useState<ConfirmedLocation | null>(() =>
    loadSavedLocation()
  );
  const [notifEnabled, setNotifEnabled] = useState<boolean>(false);
  const [notifDeniedMsg, setNotifDeniedMsg] = useState<string | null>(null);
  const [notifBusy, setNotifBusy] = useState<boolean>(false);

  const [gpsPendingSuggestion, setGpsPendingSuggestion] = useState<GpsWeatherResponse | null>(null);
  const [gpsErrorMsg, setGpsErrorMsg] = useState<string | null>(null);
  const [gpsLoading, setGpsLoading] = useState<boolean>(false);

  const [churuLive, setChuruLive] = useState<ChuruLiveBundle | null>(null);
  const [pilotWeatherCache, setPilotWeatherCache] = useState<Record<string, PilotWeatherResponse>>({});
  const [weatherLoading, setWeatherLoading] = useState<boolean>(false);
  const [weatherError, setWeatherError] = useState<string | null>(null);
  const weatherSeqRef = useRef<number>(0);
  const weatherAbortRef = useRef<AbortController | null>(null);

  const [ttsNotice, setTtsNotice] = useState<string | null>(null);
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false);

  const [alerts, setAlerts] = useState<InAppAlert[]>([]);
  const [alertReadMap, setAlertReadMap] = useState<Record<string, boolean>>(() =>
    loadAlertReadMap()
  );
  const [alertsLastCheckedUtc, setAlertsLastCheckedUtc] = useState<string | null>(null);

  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [insightsLoading, setInsightsLoading] = useState<boolean>(false);
  const [insightsOfflineFallback, setInsightsOfflineFallback] = useState<boolean>(false);
  const insightsSyncedRef = useRef<boolean>(false);
  const [market, setMarket] = useState<MarketResponse | null>(null);
  const [marketLoading, setMarketLoading] = useState<boolean>(false);

  const t = COPY[lang];

  const loadLocations = useCallback(async () => {
    try {
      const body = await fetchJsonWithTimeout<{ locations: PilotLocation[] }>(
        `${apiBaseUrl}/api/locations`,
        { timeoutMs: 15000, retries: 1 }
      );
      if (Array.isArray(body.locations) && body.locations.length >= 6) {
        setLocations(body.locations);
        locationsSyncedRef.current = true;
      }
    } catch {
      // Retain bundled 6-location registry on slow network or offline startup.
    }
  }, [apiBaseUrl]);

  const loadAlerts = useCallback(async () => {
    try {
      const body = await fetchJsonWithTimeout<{ alerts: InAppAlert[] }>(
        `${apiBaseUrl}/api/alerts?mode=ALL`,
        { timeoutMs: 15000, retries: 1 }
      );
      setAlerts(body.alerts);
      setAlertsLastCheckedUtc(new Date().toISOString());
    } catch {
      // Offline handled cleanly.
    }
  }, [apiBaseUrl]);

  const loadInsights = useCallback(async () => {
    setInsightsLoading(true);
    try {
      const data = await fetchJsonWithTimeout<InsightsResponse>(`${apiBaseUrl}/api/insights/churu`, {
        timeoutMs: 15000,
        retries: 1,
      });
      if (data?.available && data.report) {
        setInsights(data);
        setInsightsOfflineFallback(false);
        insightsSyncedRef.current = true;
      } else {
        setInsights((prev) => prev ?? CHURU_INSIGHTS_FALLBACK);
        setInsightsOfflineFallback(true);
      }
    } catch {
      // Fall back to verified bundled Churu Phase 1B evidence while preserving limitations.
      setInsights((prev) => prev ?? CHURU_INSIGHTS_FALLBACK);
      setInsightsOfflineFallback((prev) => prev || !insightsSyncedRef.current);
    } finally {
      setInsightsLoading(false);
    }
  }, [apiBaseUrl]);

  const loadLiveWeatherForPilot = useCallback(
    async (locationId: string, forceRefresh = false) => {
      if (locationId === 'churu_wmo_42170' && !forceRefresh && churuLive) {
        setWeatherError(null);
        return;
      }
      if (locationId !== 'churu_wmo_42170' && !forceRefresh && pilotWeatherCache[locationId]) {
        setWeatherError(null);
        return;
      }

      weatherAbortRef.current?.abort();
      const abortCtrl = new AbortController();
      weatherAbortRef.current = abortCtrl;
      const reqId = ++weatherSeqRef.current;

      setWeatherLoading(true);
      setWeatherError(null);
      try {
        if (locationId === 'churu_wmo_42170') {
          const path = `/api/assessment/churu/live${forceRefresh ? '?refresh=true' : ''}`;
          const data = await fetchJsonWithTimeout<ChuruLiveBundle>(`${apiBaseUrl}${path}`, {
            timeoutMs: 16000,
            retries: 1,
            externalSignal: abortCtrl.signal,
          });
          if (reqId !== weatherSeqRef.current) return;
          setChuruLive(data);
        } else {
          const data = await fetchJsonWithTimeout<PilotWeatherResponse>(
            `${apiBaseUrl}/api/weather/pilot/${locationId}/live`,
            { timeoutMs: 15000, retries: 1, externalSignal: abortCtrl.signal }
          );
          if (reqId !== weatherSeqRef.current) return;
          setPilotWeatherCache((prev) => ({ ...prev, [locationId]: data }));
        }
      } catch {
        if (abortCtrl.signal.aborted || reqId !== weatherSeqRef.current) return;
        setWeatherError(t.offlineNotice);
      } finally {
        if (reqId === weatherSeqRef.current) {
          setWeatherLoading(false);
        }
      }
    },
    [apiBaseUrl, churuLive, pilotWeatherCache, t.offlineNotice]
  );

  const loadMarket = useCallback(
    async (district?: string | null, forceRefresh = false) => {
      setMarketLoading(true);
      try {
        const params = new URLSearchParams();
        if (district) params.set('district', district);
        if (forceRefresh) params.set('refresh', 'true');
        const qs = params.toString() ? `?${params.toString()}` : '';
        const data = await fetchJsonWithTimeout<MarketResponse>(
          `${apiBaseUrl}/api/market/prices${qs}`,
          { timeoutMs: 25000, retries: 1 }
        );
        setMarket(data);
      } catch (err) {
        const isTimeout = err instanceof RequestTimeoutError;
        setMarket({
          official_url: 'https://agmarknet.gov.in/',
          status: isTimeout ? 'frontend_timeout' : 'backend_unreachable',
          reason_code: isTimeout ? 'frontend_timeout' : 'backend_unreachable',
          scope: 'unavailable',
          requested_district: district ?? null,
          checked_at_utc: new Date().toISOString(),
          prices_retrieved: false,
          records: [],
          highest_comparable: null,
          message_en: isTimeout ? COPY.en.marketTimeoutBody : COPY.en.marketBackendUnreachableBody,
          message_hi: isTimeout ? COPY.hi.marketTimeoutBody : COPY.hi.marketBackendUnreachableBody,
        });
      } finally {
        setMarketLoading(false);
      }
    },
    [apiBaseUrl]
  );

  useEffect(() => {
    void loadLocations();
    void loadAlerts();
    void loadInsights();
    void getBackgroundAlertsStatus().then((st) => {
      if (st) setNotifEnabled(st.enabled);
    });
    void consumePendingOpenAlertsFlag().then((shouldOpen) => {
      if (shouldOpen) {
        setShowAlerts(true);
        void loadAlerts();
      }
    });
    let listenerHandle: { remove: () => Promise<void> } | null = null;
    void subscribeOpenAlerts(() => {
      setShowAlerts(true);
      void loadAlerts();
    }).then((h) => {
      listenerHandle = h;
    });
    return () => {
      void listenerHandle?.remove();
    };
  }, [loadAlerts, loadInsights, loadLocations]);

  useEffect(() => {
    try {
      window.localStorage.setItem('pala.v2.lang', lang);
    } catch {
      // Ignore storage errors cleanly.
    }
  }, [lang]);

  useEffect(() => {
    savePrivateLocation(confirmedLocation);
    const pilotId = confirmedLocation?.kind === 'pilot' ? confirmedLocation.locationId : '';
    void syncBackgroundAlertPreferences(pilotId, lang, apiBaseUrl);
  }, [apiBaseUrl, confirmedLocation, lang]);

  useEffect(() => {
    if (confirmedLocation?.kind === 'pilot') {
      void loadLiveWeatherForPilot(confirmedLocation.locationId, false);
    }
  }, [confirmedLocation, loadLiveWeatherForPilot]);

  const selectedPilotLoc =
    confirmedLocation?.kind === 'pilot'
      ? locations.find((l) => l.location_id === confirmedLocation.locationId) ?? null
      : null;

  useEffect(() => {
    if (activeTab === 'insights' && !insightsSyncedRef.current && !insightsLoading) {
      void loadInsights();
    }
  }, [activeTab, insightsLoading, loadInsights]);

  useEffect(() => {
    const handleResumeOrOnline = () => {
      if (document.visibilityState === 'hidden') return;
      if (!locationsSyncedRef.current) void loadLocations();
      if (!insightsSyncedRef.current) void loadInsights();
      void loadAlerts();
      if (confirmedLocation?.kind === 'pilot' && weatherError) {
        void loadLiveWeatherForPilot(confirmedLocation.locationId, true);
      }
    };
    document.addEventListener('visibilitychange', handleResumeOrOnline);
    window.addEventListener('online', handleResumeOrOnline);
    window.addEventListener('focus', handleResumeOrOnline);
    return () => {
      document.removeEventListener('visibilitychange', handleResumeOrOnline);
      window.removeEventListener('online', handleResumeOrOnline);
      window.removeEventListener('focus', handleResumeOrOnline);
    };
  }, [confirmedLocation, loadAlerts, loadInsights, loadLiveWeatherForPilot, loadLocations, weatherError]);

  useEffect(() => {
    if (activeTab === 'market') {
      const targetDistrict = selectedPilotLoc?.district ?? null;
      if (!market || market.requested_district !== targetDistrict) {
        void loadMarket(targetDistrict, false);
      }
    }
  }, [activeTab, loadMarket, market, selectedPilotLoc?.district]);

  const handleUseMyLocation = async () => {
    setGpsPendingSuggestion(null);
    setGpsErrorMsg(null);
    setGpsLoading(true);
    const fix = await acquireDeviceLocation();
    if (!fix.ok) {
      setGpsLoading(false);
      switch (fix.reason) {
        case 'permission_denied':
          setGpsErrorMsg(t.gpsDenied);
          break;
        case 'gps_disabled':
          setGpsErrorMsg(t.gpsDisabled);
          break;
        case 'timeout':
          setGpsErrorMsg(t.gpsTimeout);
          break;
        case 'unsupported':
          setGpsErrorMsg(t.gpsUnsupported);
          break;
        default:
          setGpsErrorMsg(t.gpsUnavailable);
      }
      return;
    }

    try {
      const res = await fetchJsonWithTimeout<GpsWeatherResponse>(
        `${apiBaseUrl}/api/weather/gps-weather`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            latitude: fix.latitude,
            longitude: fix.longitude,
            accuracy_m: fix.accuracy_m,
          }),
          timeoutMs: 16000,
          retries: 1,
        }
      );
      setGpsLoading(false);

      if (res.gps.status === 'SUGGEST_CHURU' && res.gps.requires_confirmation) {
        // Never silently map to Churu — ask explicit confirmation first.
        setGpsPendingSuggestion(res);
      } else if (res.gps.status === 'UNSUPPORTED_AREA') {
        // Outside Churu coverage (including outside Rajasthan): show genuine local Open-Meteo weather directly,
        // clearly stating frost assessment is unavailable.
        setConfirmedLocation({
          kind: 'gps_outside',
          areaLabel: res.area_label,
          currentTempC: res.weather?.current_temperature_c ?? null,
          tonightMinC: res.weather?.tonight_min_c ?? null,
          fetchedAtUtc: res.weather?.fetched_at_utc ?? null,
        });
      } else {
        setGpsErrorMsg(lang === 'hi' ? res.gps.message_hi : res.gps.message_en);
      }
    } catch {
      setGpsLoading(false);
      setGpsErrorMsg(t.offlineNotice);
    }
  };

  const regionDisplayName = (): string => {
    if (!confirmedLocation) {
      return lang === 'hi' ? 'राजस्थान' : 'Rajasthan';
    }
    if (confirmedLocation.kind === 'gps_outside') {
      return confirmedLocation.areaLabel;
    }
    return localizeLocationName(
      confirmedLocation.locationId,
      selectedPilotLoc?.name ?? 'Churu',
      lang
    );
  };

  const buildContextualSpeech = (): string => {
    const region = regionDisplayName();
    if (showAlerts) {
      if (!confirmedLocation) {
        return `${t.selectLocationPrompt} ${t.liveUpdateBadge}.`;
      }
      if (confirmedLocation.kind === 'gps_outside' || confirmedLocation.locationId !== 'churu_wmo_42170') {
        return `${region}. ${t.unsupportedAssessmentTitle}. ${t.liveUpdateBadge}.`;
      }
      if (churuLive) {
        return `${region}. ${stateHeadline(churuLive.assessment.state, lang)}. ${t.liveUpdateBadge}.`;
      }
      return `${region}. ${t.liveUpdateBadge}.`;
    }

    if (activeTab === 'market') {
      if (market?.prices_retrieved && market.records.length > 0) {
        const top = market.records[0];
        const crop = localizeCropName(top.crop, lang);
        const priceSpoken = formatInrPrice(top.modal_price, top.unit, lang);
        return lang === 'hi'
          ? `${region}। मंडी ${top.mandi}, ${crop}, भाव ${priceSpoken}।`
          : `${region}. ${top.mandi}, ${crop}, modal price ${priceSpoken}.`;
      }
      return `${region}. ${lang === 'hi' ? (market?.message_hi ?? t.marketUnavailableBody) : (market?.message_en ?? t.marketUnavailableBody)}`;
    }

    if (activeTab === 'insights') {
      if (confirmedLocation?.kind === 'pilot' && confirmedLocation.locationId === 'churu_wmo_42170') {
        return lang === 'hi'
          ? 'जनवरी और दिसंबर 2026 में चूरू स्टेशन पर 12 जनवरी को दर्ज तापमान 2.0 डिग्री और ECMWF अनुमान 2.2 डिग्री रहा।'
          : 'In Churu validation across January and December 2026, January 12 recorded 2.0 degrees Celsius and ECMWF forecast 2.2 degrees.';
      }
      const locLabel = confirmedLocation ? region : t.noLocationSelected;
      return `${locLabel}. ${t.researchUnavailableTitle}.`;
    }

    if (!confirmedLocation) {
      return `${t.initialTitle}. ${t.initialSubtitle}`;
    }

    if (confirmedLocation.kind === 'gps_outside') {
      const cur =
        confirmedLocation.currentTempC !== null ? `${confirmedLocation.currentTempC.toFixed(1)}` : '';
      return lang === 'hi'
        ? `${region}। ${cur ? `वर्तमान तापमान ${cur} डिग्री। ` : ''}${t.unsupportedAssessmentTitle}।`
        : `${region}. ${cur ? `Current temperature ${cur} degrees. ` : ''}${t.unsupportedAssessmentTitle}.`;
    }

    if (confirmedLocation.locationId !== 'churu_wmo_42170') {
      const p = pilotWeatherCache[confirmedLocation.locationId];
      return lang === 'hi'
        ? `${region}। ${p?.tonight_min_c !== null && p?.tonight_min_c !== undefined ? `संभावित न्यूनतम ${p.tonight_min_c.toFixed(1)} डिग्री। ` : ''}${t.unsupportedAssessmentTitle}।`
        : `${region}. ${p?.tonight_min_c !== null && p?.tonight_min_c !== undefined ? `Predicted minimum ${p.tonight_min_c.toFixed(1)} degrees. ` : ''}${t.unsupportedAssessmentTitle}.`;
    }

    if (!churuLive) {
      return t.loadingWeather;
    }
    const a = churuLive.assessment;
    const minStr =
      a.ecmwf_full_window_min_c !== null ? a.ecmwf_full_window_min_c.toFixed(1) : null;
    return lang === 'hi'
      ? `${region}। ${minStr ? `आज रात का न्यूनतम ${minStr} डिग्री। ` : ''}${stateHeadline(a.state, lang)}। ${stateNextStep(a.state, lang)}`
      : `${region}. ${minStr ? `Tonight minimum ${minStr} degrees Celsius. ` : ''}${stateHeadline(a.state, lang)}. ${stateNextStep(a.state, lang)}`;
  };

  const handleListen = async () => {
    setTtsNotice(null);
    if (isSpeaking) {
      await stopSpeaking();
      setIsSpeaking(false);
      return;
    }
    const text = buildContextualSpeech();
    setIsSpeaking(true);
    const outcome = await speakAssessment(text, lang);
    if (!outcome.spoken) {
      setIsSpeaking(false);
      setTtsNotice(lang === 'hi' ? t.hindiVoiceMissing : t.englishVoiceMissing);
    } else {
      window.setTimeout(() => setIsSpeaking(false), 6000);
    }
  };

  const handleToggleRead = async (alert: InAppAlert) => {
    const nextRead = !(alertReadMap[alert.alert_id] ?? alert.is_read);
    const updatedMap = { ...alertReadMap, [alert.alert_id]: nextRead };
    setAlertReadMap(updatedMap);
    saveAlertReadMap(updatedMap);
    setAlerts((prev) =>
      prev.map((a) => (a.alert_id === alert.alert_id ? { ...a, is_read: nextRead } : a))
    );
    try {
      await fetchJsonWithTimeout(`${apiBaseUrl}/api/alerts/${alert.alert_id}/read`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_read: nextRead }),
        timeoutMs: 6000,
      });
    } catch {
      // Read/unread state stays stored privately on-device even when using read-only cloud API.
    }
  };

  const handleToggleBackgroundAlerts = async () => {
    setNotifDeniedMsg(null);
    setNotifBusy(true);
    const nextWant = !notifEnabled;
    const st = await setBackgroundAlertsEnabled(nextWant);
    setNotifBusy(false);
    if (!st) {
      // Web / browser fallback: store preference locally while WorkManager runs on Android
      setNotifEnabled(nextWant);
      return;
    }
    setNotifEnabled(st.enabled);
    if (st.permissionDenied) {
      setNotifDeniedMsg(t.notifPermissionDenied);
    }
  };

  // Farmer-facing inbox hides developer TEST entries and overlays private on-device read status
  const visibleAlerts = alerts
    .filter((a) => a.data_mode !== 'TEST')
    .map((a) => ({
      ...a,
      is_read: alertReadMap[a.alert_id] ?? a.is_read,
    }));
  const unreadCount = visibleAlerts.filter((a) => !a.is_read).length;

  const currentForecastCheckUtc = (() => {
    if (confirmedLocation?.kind === 'gps_outside') {
      return confirmedLocation.fetchedAtUtc;
    }
    if (confirmedLocation?.kind === 'pilot') {
      if (confirmedLocation.locationId === 'churu_wmo_42170') {
        return churuLive?.assessment.fetched_at_utc ?? null;
      }
      return pilotWeatherCache[confirmedLocation.locationId]?.fetched_at_utc ?? null;
    }
    return alertsLastCheckedUtc;
  })();

  const liveInformationalHeadline = (() => {
    if (!confirmedLocation) {
      return t.selectLocationPrompt;
    }
    if (confirmedLocation.kind === 'gps_outside') {
      return t.unsupportedAssessmentTitle;
    }
    if (confirmedLocation.locationId !== 'churu_wmo_42170') {
      return t.unsupportedAssessmentTitle;
    }
    if (churuLive) {
      return stateHeadline(churuLive.assessment.state, lang);
    }
    return t.loadingWeather;
  })();

  const liveInformationalTemp = (() => {
    if (!confirmedLocation) return null;
    if (confirmedLocation.kind === 'gps_outside') {
      return confirmedLocation.currentTempC ?? confirmedLocation.tonightMinC;
    }
    if (confirmedLocation.locationId !== 'churu_wmo_42170') {
      const p = pilotWeatherCache[confirmedLocation.locationId];
      return p?.current_temperature_c ?? p?.tonight_min_c ?? null;
    }
    return churuLive?.current_temperature_c ?? churuLive?.assessment.ecmwf_full_window_min_c ?? null;
  })();

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand-block">
          <svg viewBox="0 0 24 24" className="brand-svg" aria-hidden="true">
            <path
              d="M12 2v20M4.93 4.93l14.14 14.14M2 12h20M4.93 19.07L19.07 4.93"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
          <span className="brand-name">{t.brand}</span>
        </div>

        <div className="top-actions">
          <div className="lang-switch" role="group" aria-label="Language">
            <button
              type="button"
              className={`lang-btn ${lang === 'en' ? 'active' : ''}`}
              onClick={() => setLang('en')}
            >
              EN
            </button>
            <button
              type="button"
              className={`lang-btn ${lang === 'hi' ? 'active' : ''}`}
              onClick={() => setLang('hi')}
            >
              हिंदी
            </button>
          </div>

          <button
            type="button"
            className={`icon-circle-btn ${showAlerts ? 'active' : ''}`}
            aria-label={t.alertsLabel}
            onClick={() => {
              setShowAlerts((v) => !v);
              void loadAlerts();
            }}
          >
            <svg viewBox="0 0 24 24" className="header-icon" aria-hidden="true">
              <path
                d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4a1.5 1.5 0 0 0-3 0v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"
                fill="currentColor"
              />
            </svg>
            {unreadCount > 0 && <span className="bell-badge">{unreadCount}</span>}
          </button>
        </div>
      </header>

      <main className="main-content">
        {ttsNotice && (
          <div className="tts-toast" role="status">
            {ttsNotice}
          </div>
        )}

        {showAlerts ? (
          /* Screen 5 — Alerts */
          <section className="screen-stack" aria-labelledby="alerts-heading">
            <div className="row-between">
              <h1 id="alerts-heading" className="page-title">
                {t.alertsTitle}
              </h1>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setShowAlerts(false)}
              >
                {t.backBtn}
              </button>
            </div>

            {/* Central informational weather update card (live warnings disabled; no internal Listen or test controls) */}
            <div className="alert-status-hero">
              <div className="alert-bell-circle" aria-hidden="true">
                <svg viewBox="0 0 24 24" className="alert-hero-icon">
                  <path
                    d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4a1.5 1.5 0 0 0-3 0v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"
                    fill="currentColor"
                  />
                </svg>
              </div>
              <span className="pill-mustard">{t.liveUpdateBadge}</span>
              <h2 className="alert-hero-title">
                {liveInformationalTemp !== null
                  ? `${liveInformationalTemp.toFixed(1)}°C · ${liveInformationalHeadline}`
                  : liveInformationalHeadline}
              </h2>
              {confirmedLocation?.kind === 'pilot' &&
                confirmedLocation.locationId === 'churu_wmo_42170' &&
                churuLive?.assessment.models_cross_threshold && (
                  <span className="pill-neutral">{t.uncertaintyBadge}</span>
                )}
              <div className="alert-meta-grid">
                <div>
                  <span className="small muted">{t.selectedLocationLabel}: </span>
                  <strong className="small">
                    {confirmedLocation ? regionDisplayName() : t.noLocationSelected}
                  </strong>
                </div>
                <div>
                  <span className="small muted">{t.lastForecastCheckLabel}: </span>
                  <strong className="small">{formatTimeShort(currentForecastCheckUtc)}</strong>
                </div>
              </div>
              <div className="row-between" style={{ width: '100%' }}>
                <span className="small muted">{t.coldAlertToggleLabel}</span>
                <button
                  type="button"
                  className={`chip-btn ${notifEnabled ? 'active' : ''}`}
                  disabled={notifBusy}
                  onClick={() => void handleToggleBackgroundAlerts()}
                >
                  {notifEnabled ? t.toggleOn : t.toggleOff}
                </button>
              </div>
              <p className="small muted" style={{ margin: 0, textAlign: 'center' }}>
                {confirmedLocation?.kind === 'pilot' &&
                confirmedLocation.locationId === 'churu_wmo_42170'
                  ? t.notifScopeChuru
                  : t.notifScopeOther}
              </p>
              {notifDeniedMsg && <p className="note-box small">{notifDeniedMsg}</p>}
            </div>

            {/* Compact past-night / historical alert list */}
            <div className="soft-card stack">
              <div className="card-kicker">{t.pastNightAlertsHeading}</div>
              {visibleAlerts.length === 0 ? (
                <p className="muted small">{t.noReplayAlerts}</p>
              ) : (
                <ul className="alert-list">
                  {visibleAlerts.slice(0, 6).map((alert) => {
                    const badge =
                      alert.data_mode === 'REPLAY' ? t.badgeHistorical : t.badgeLive;
                    const headline =
                      alert.data_mode === 'REPLAY'
                        ? t.historicalAlertHeadline
                        : stateHeadline(alert.assessment_state, lang);
                    const locLabel = localizeLocationName(
                      alert.location_id,
                      alert.location_name,
                      lang
                    );
                    return (
                      <li
                        key={alert.alert_id}
                        className={`alert-entry ${alert.is_read ? 'read' : ''}`}
                      >
                        <div className="row-between">
                          <span className="pill-mustard">{badge}</span>
                          <button
                            type="button"
                            className="btn-ghost"
                            onClick={() => void handleToggleRead(alert)}
                          >
                            {alert.is_read ? t.markUnread : t.markRead}
                          </button>
                        </div>
                        <p className="alert-title">{headline}</p>
                        <p className="small muted">
                          {locLabel} · {alert.night_window_ist}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </section>
        ) : (
          <>
            {activeTab === 'home' && (
              <>
                {!confirmedLocation ? (
                  /* Screen 1 — Initial Home (NO historical card, NO Churu auto-assign) */
                  <section className="screen-stack" aria-labelledby="initial-title">
                    <div className="initial-hero-card">
                      <LocationHeroIllustration />
                      <h1 id="initial-title" className="hero-title">
                        {t.initialTitle}
                      </h1>
                      <p className="muted">{t.initialSubtitle}</p>

                      <button
                        type="button"
                        className="btn-primary btn-large"
                        onClick={() => void handleUseMyLocation()}
                        disabled={gpsLoading}
                      >
                        {gpsLoading ? t.checkingGps : t.useMyLocation}
                      </button>

                      {gpsErrorMsg && <div className="note-box small">{gpsErrorMsg}</div>}
                      {gpsPendingSuggestion && (
                        <div className="note-box stack">
                          <p className="small" style={{ margin: 0 }}>
                            {lang === 'hi'
                              ? gpsPendingSuggestion.gps.message_hi
                              : gpsPendingSuggestion.gps.message_en}
                          </p>
                          <div className="btn-row">
                            <button
                              type="button"
                              className="btn-primary"
                              onClick={() => {
                                setConfirmedLocation({
                                  kind: 'pilot',
                                  locationId: 'churu_wmo_42170',
                                });
                                setGpsPendingSuggestion(null);
                              }}
                            >
                              {t.confirmChuruBtn}
                            </button>
                            <button
                              type="button"
                              className="btn-secondary"
                              onClick={() => setGpsPendingSuggestion(null)}
                            >
                              {t.chooseManuallyBtn}
                            </button>
                          </div>
                        </div>
                      )}

                      <div className="manual-picker">
                        <label htmlFor="manual-location-select" className="field-label">
                          {t.manualSelectLabel}
                        </label>
                        <select
                          id="manual-location-select"
                          className="select-input"
                          value=""
                          onChange={(e) => {
                            if (e.target.value) {
                              setConfirmedLocation({ kind: 'pilot', locationId: e.target.value });
                              setGpsPendingSuggestion(null);
                              setGpsErrorMsg(null);
                            }
                          }}
                        >
                          <option value="">{t.manualPlaceholder}</option>
                          {locations.map((loc) => (
                            <option key={loc.location_id} value={loc.location_id}>
                              {localizeLocationName(loc.location_id, loc.name, lang)}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </section>
                ) : (
                  /* Screen 2 — Location Confirmed (Live weather only, clean farmer UI) */
                  <section className="screen-stack" aria-labelledby="region-heading">
                    <div className="region-header">
                      <div>
                        <h1 id="region-heading" className="region-title">
                          {regionDisplayName()}
                        </h1>
                      </div>
                      <button
                        type="button"
                        className="btn-ghost"
                        onClick={() => {
                          setConfirmedLocation(null);
                          setGpsPendingSuggestion(null);
                          setWeatherError(null);
                        }}
                      >
                        {t.changeLocation}
                      </button>
                    </div>

                    {confirmedLocation.kind === 'gps_outside' ? (
                      <div className="stack">
                        <div className="assessment-hero tone-warn">
                          <div className="temp-display-row">
                            <span className="temp-giant">
                              {confirmedLocation.currentTempC !== null
                                ? `${confirmedLocation.currentTempC.toFixed(1)}°C`
                                : confirmedLocation.tonightMinC !== null
                                  ? `${confirmedLocation.tonightMinC.toFixed(1)}°C`
                                  : '--°C'}
                            </span>
                            <div className="temp-caption">
                              <span>
                                {confirmedLocation.currentTempC !== null
                                  ? t.currentTempLabel
                                  : t.forecastTempLabel}
                              </span>
                            </div>
                          </div>
                          <h2 className="assessment-headline">{t.unsupportedAssessmentTitle}</h2>
                          <p className="small muted" style={{ margin: 0 }}>
                            {t.lastUpdated}: {formatTimeShort(confirmedLocation.fetchedAtUtc)}
                          </p>
                        </div>
                        <LocationHeroIllustration />
                      </div>
                    ) : confirmedLocation.locationId !== 'churu_wmo_42170' ? (
                      <div className="stack">
                        {weatherLoading && <p className="muted">{t.loadingWeather}</p>}
                        {weatherError && (
                          <div className="note-box stack">
                            <span>{weatherError}</span>
                            <button
                              type="button"
                              className="btn-secondary align-start"
                              onClick={() =>
                                void loadLiveWeatherForPilot(confirmedLocation.locationId, true)
                              }
                            >
                              {t.retryMarketBtn}
                            </button>
                          </div>
                        )}
                        {!weatherLoading && !weatherError && (
                          <div className="assessment-hero tone-warn">
                            <div className="temp-display-row">
                              <span className="temp-giant">
                                {pilotWeatherCache[confirmedLocation.locationId]
                                  ?.current_temperature_c !== null &&
                                pilotWeatherCache[confirmedLocation.locationId]
                                  ?.current_temperature_c !== undefined
                                  ? `${pilotWeatherCache[confirmedLocation.locationId].current_temperature_c?.toFixed(1)}°C`
                                  : pilotWeatherCache[confirmedLocation.locationId]?.tonight_min_c !==
                                        null &&
                                      pilotWeatherCache[confirmedLocation.locationId]?.tonight_min_c !==
                                        undefined
                                    ? `${pilotWeatherCache[confirmedLocation.locationId].tonight_min_c?.toFixed(1)}°C`
                                    : '--°C'}
                              </span>
                              <div className="temp-caption">
                                <span>
                                  {pilotWeatherCache[confirmedLocation.locationId]
                                    ?.current_temperature_c !== null &&
                                  pilotWeatherCache[confirmedLocation.locationId]
                                    ?.current_temperature_c !== undefined
                                    ? t.currentTempLabel
                                    : t.forecastTempLabel}
                                </span>
                              </div>
                            </div>
                            <h2 className="assessment-headline">{t.unsupportedAssessmentTitle}</h2>
                            <p className="small muted" style={{ margin: 0 }}>
                              {t.lastUpdated}:{' '}
                              {formatTimeShort(
                                pilotWeatherCache[confirmedLocation.locationId]?.fetched_at_utc ??
                                  null
                              )}
                            </p>
                          </div>
                        )}
                        <StationMapCard
                          selectedName={regionDisplayName()}
                          latitude={selectedPilotLoc?.latitude ?? 27.5}
                          longitude={selectedPilotLoc?.longitude ?? 75.0}
                          mapLabel={t.mapIllustrativeLabel}
                          mapCaption={t.mapCaption}
                        />
                      </div>
                    ) : (
                      /* Churu verified live weather + cold assessment */
                      <div className="stack">
                        {weatherLoading && <p className="muted">{t.loadingWeather}</p>}
                        {weatherError && (
                          <div className="note-box stack">
                            <span>{weatherError}</span>
                            <button
                              type="button"
                              className="btn-secondary align-start"
                              onClick={() =>
                                void loadLiveWeatherForPilot(confirmedLocation.locationId, true)
                              }
                            >
                              {t.retryMarketBtn}
                            </button>
                          </div>
                        )}

                        {churuLive && !weatherLoading && (
                          <div className="stack">
                            <div
                              className={`assessment-hero ${
                                churuLive.assessment.state === 'INCOMPLETE_OR_STALE_FORECAST'
                                  ? 'tone-warn'
                                  : churuLive.assessment.cold_signal.includes('COLD')
                                    ? 'tone-cold'
                                    : 'tone-safe'
                              }`}
                            >
                              <div className="temp-display-row">
                                <span className="temp-giant">
                                  {churuLive.current_temperature_c !== null
                                    ? `${churuLive.current_temperature_c.toFixed(1)}°C`
                                    : churuLive.assessment.ecmwf_full_window_min_c !== null
                                      ? `${churuLive.assessment.ecmwf_full_window_min_c.toFixed(1)}°C`
                                      : '--°C'}
                                </span>
                                <div className="temp-caption">
                                  <span>
                                    {churuLive.current_temperature_c !== null
                                      ? t.currentTempLabel
                                      : t.forecastTempLabel}
                                  </span>
                                </div>
                              </div>

                              {churuLive.assessment.models_cross_threshold && (
                                <span className="pill-mustard align-start">
                                  {t.uncertaintyBadge}
                                </span>
                              )}

                              <h2 className="assessment-headline">
                                {stateHeadline(churuLive.assessment.state, lang)}
                              </h2>
                              <p className="small muted" style={{ margin: 0 }}>
                                {t.lastUpdated}:{' '}
                                {formatTimeShort(churuLive.assessment.fetched_at_utc)}
                              </p>
                            </div>

                            <div className="next-step-card">
                              <div className="card-kicker">{t.nextStepTitle}</div>
                              <p className="small" style={{ margin: 0 }}>
                                {stateNextStep(churuLive.assessment.state, lang)}
                              </p>
                            </div>

                            <StationMapCard
                              selectedName={regionDisplayName()}
                              latitude={selectedPilotLoc?.latitude ?? 28.25}
                              longitude={selectedPilotLoc?.longitude ?? 74.92}
                              mapLabel={t.mapIllustrativeLabel}
                              mapCaption={t.mapCaption}
                            />
                          </div>
                        )}
                      </div>
                    )}
                  </section>
                )}
              </>
            )}

            {activeTab === 'insights' && (
              <ResearchView
                lang={lang}
                insights={insights}
                loading={insightsLoading}
                isOfflineFallback={insightsOfflineFallback}
                onRetry={() => void loadInsights()}
                selectedLocationId={
                  confirmedLocation?.kind === 'pilot' ? confirmedLocation.locationId : null
                }
                selectedLocationName={regionDisplayName()}
                hasSelectedLocation={confirmedLocation !== null}
              />
            )}

            {activeTab === 'market' && (
              <section className="screen-stack" aria-labelledby="market-heading">
                <h1 id="market-heading" className="region-title">
                  {regionDisplayName()} · {t.navMarket}
                </h1>

                {marketLoading && <p className="muted">{t.loadingWeather}</p>}

                {market && !marketLoading && (
                  <div className="stack">
                    {market.prices_retrieved && market.records.length > 0 ? (
                      <>
                        {market.scope !== 'district' && (
                          <p className="market-scope-note">{t.marketScopeRajasthan}</p>
                        )}

                        {market.highest_comparable && (
                          <div className="note-box small">
                            {t.marketComparableNote(
                              localizeCropName(market.highest_comparable.crop, lang),
                              market.highest_comparable.variety,
                              market.highest_comparable.grade,
                              market.highest_comparable.reported_date,
                              market.highest_comparable.mandi,
                              market.highest_comparable.modal_price,
                              lang === 'hi' ? t.unitQuintal : market.highest_comparable.unit,
                              market.highest_comparable.compared_markets_count
                            )}
                          </div>
                        )}

                        {market.records.slice(0, 10).map((rec, i) => (
                          <div
                            key={`${rec.crop}-${rec.mandi}-${rec.reported_date}-${i}`}
                            className="soft-card"
                          >
                            <div className="market-card-top">
                              <MustardCropIllustration />
                              <div>
                                <div className="market-mandi">{rec.mandi}</div>
                                {rec.district && (
                                  <div className="small muted">
                                    {localizeDistrictName(null, rec.district, lang)}
                                  </div>
                                )}
                                <div className="market-crop">
                                  {localizeCropName(rec.crop, lang)}
                                </div>
                              </div>
                              <div className="market-price">
                                {formatInrPrice(rec.modal_price, rec.unit, lang)}
                              </div>
                            </div>
                            {rec.is_highest_comparable && (
                              <span className="pill-neutral align-start">
                                {t.marketHighestBadge}
                              </span>
                            )}
                            <div className="small muted">
                              {rec.reported_date} · {rec.source}
                            </div>
                          </div>
                        ))}
                      </>
                    ) : (
                      <div className="soft-card stack">
                        <div className="market-card-top">
                          <MustardCropIllustration />
                          <div>
                            <div className="market-crop">{t.marketCropDefault}</div>
                          </div>
                        </div>
                        <p className="empty-state-title">
                          {market.status === 'missing_api_key'
                            ? t.marketMissingKeyTitle
                            : market.status === 'no_matching_records'
                              ? t.marketNoRecordsTitle
                              : market.status === 'upstream_timeout' ||
                                  market.status === 'frontend_timeout'
                                ? t.marketTimeoutTitle
                                : market.status === 'backend_unreachable'
                                  ? t.marketBackendUnreachableTitle
                                  : market.status === 'upstream_error'
                                    ? t.marketUpstreamErrorTitle
                                    : t.marketUnavailableTitle}
                        </p>
                        <p className="muted small">
                          {lang === 'hi' ? market.message_hi : market.message_en}
                        </p>
                        <button
                          type="button"
                          className="btn-secondary align-start"
                          onClick={() => void loadMarket(selectedPilotLoc?.district ?? null, true)}
                        >
                          {t.retryMarketBtn}
                        </button>
                      </div>
                    )}

                    <div className="btn-row">
                      {market.prices_retrieved && (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => void loadMarket(selectedPilotLoc?.district ?? null, true)}
                        >
                          {t.retryMarketBtn}
                        </button>
                      )}
                      <a
                        href={market.official_url}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-primary link-btn"
                      >
                        {t.viewMorePrices}
                      </a>
                    </div>
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </main>

      <BottomNav
        activeTab={activeTab}
        showSubView={showAlerts}
        lang={lang}
        isSpeaking={isSpeaking}
        onSelectTab={(tab) => {
          setShowAlerts(false);
          setActiveTab(tab);
        }}
        onListen={() => void handleListen()}
      />
    </div>
  );
}
