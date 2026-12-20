import { useCallback, useEffect, useRef, useState } from 'react';
import { BottomNav, type PrimaryTab } from './components/BottomNav';
import {
  LocationHeroIllustration,
  MustardCropIllustration,
  StationMapCard,
} from './components/RegionIllustration';
import { ResearchView, type InsightsResponse } from './components/ResearchView';
import { getApiBaseUrl } from './config';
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
import { speakAssessment, stopSpeaking } from './tts';

type AlertModeFilter = 'ALL' | 'REPLAY' | 'TEST';

interface PilotLocation {
  location_id: string;
  name: string;
  district: string;
  latitude: number;
  longitude: number;
}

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

class RequestTimeoutError extends Error {
  constructor() {
    super('REQUEST_TIMEOUT');
  }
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

async function fetchJsonWithTimeout<T>(
  url: string,
  opts: RequestInit & { timeoutMs?: number; externalSignal?: AbortSignal } = {}
): Promise<T> {
  const { timeoutMs = 8000, externalSignal, ...init } = opts;
  const controller = new AbortController();
  let timedOut = false;
  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  externalSignal?.addEventListener('abort', onAbort);
  try {
    const res = await fetch(url, { ...init, signal: controller.signal });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (timedOut) {
      throw new RequestTimeoutError();
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
    externalSignal?.removeEventListener('abort', onAbort);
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

export default function App() {
  const apiBaseUrl = getApiBaseUrl();
  const [lang, setLang] = useState<Lang>('en');
  const [activeTab, setActiveTab] = useState<PrimaryTab>('home');
  const [showAlerts, setShowAlerts] = useState<boolean>(false);

  const [locations, setLocations] = useState<PilotLocation[]>([]);
  const [confirmedLocation, setConfirmedLocation] = useState<ConfirmedLocation | null>(null);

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
  const [alertsLastCheckedUtc, setAlertsLastCheckedUtc] = useState<string | null>(null);
  const [alertFilter, setAlertFilter] = useState<AlertModeFilter>('ALL');
  const [alertsNotice, setAlertsNotice] = useState<string | null>(null);

  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [market, setMarket] = useState<MarketResponse | null>(null);
  const [marketLoading, setMarketLoading] = useState<boolean>(false);

  const t = COPY[lang];

  const loadLocations = useCallback(async () => {
    try {
      const body = await fetchJsonWithTimeout<{ locations: PilotLocation[] }>(
        `${apiBaseUrl}/api/locations`,
        { timeoutMs: 6000 }
      );
      setLocations(body.locations);
    } catch {
      // Offline handled cleanly.
    }
  }, [apiBaseUrl]);

  const loadAlerts = useCallback(
    async (filter: AlertModeFilter = 'ALL') => {
      try {
        const body = await fetchJsonWithTimeout<{ alerts: InAppAlert[] }>(
          `${apiBaseUrl}/api/alerts?mode=${filter}`,
          { timeoutMs: 6000 }
        );
        setAlerts(body.alerts);
        setAlertsLastCheckedUtc(new Date().toISOString());
      } catch {
        // Offline handled cleanly.
      }
    },
    [apiBaseUrl]
  );

  const loadInsights = useCallback(async () => {
    try {
      const data = await fetchJsonWithTimeout<InsightsResponse>(`${apiBaseUrl}/api/insights/churu`, {
        timeoutMs: 6000,
      });
      setInsights(data);
    } catch {
      // Offline handled cleanly.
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
            timeoutMs: 12000,
            externalSignal: abortCtrl.signal,
          });
          if (reqId !== weatherSeqRef.current) return;
          setChuruLive(data);
        } else {
          const data = await fetchJsonWithTimeout<PilotWeatherResponse>(
            `${apiBaseUrl}/api/weather/pilot/${locationId}/live`,
            { timeoutMs: 10000, externalSignal: abortCtrl.signal }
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
          { timeoutMs: 25000 }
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
    void loadAlerts(alertFilter);
    void loadInsights();
  }, [alertFilter, loadAlerts, loadInsights, loadLocations]);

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
          timeoutMs: 10000,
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
      if (alerts.length === 0) {
        return `${t.liveStatusDisabled}. ${t.liveStatusExplain}`;
      }
      const first = alerts[0];
      const msg =
        first.data_mode === 'REPLAY'
          ? t.historicalAlertHeadline
          : first.data_mode === 'TEST'
            ? t.testAlertHeadline
            : stateHeadline(first.assessment_state, lang);
      return `${t.liveStatusDisabled}. ${msg}`;
    }

    if (activeTab === 'market') {
      if (market?.prices_retrieved && market.records.length > 0) {
        const top = market.records[0];
        const crop = localizeCropName(top.crop, lang);
        const unit = lang === 'hi' ? t.unitQuintal : top.unit;
        return lang === 'hi'
          ? `${region}। ${crop}, मंडी ${top.mandi}, भाव ${top.modal_price} ${unit}।`
          : `${region}. ${crop} at ${top.mandi}, modal price ${top.modal_price} ${unit}.`;
      }
      return `${region}. ${t.marketUnavailableBody}`;
    }

    if (activeTab === 'insights') {
      return lang === 'hi'
        ? 'जनवरी और दिसंबर 2026 में चूरू स्टेशन पर 12 जनवरी को दर्ज तापमान 2.0 डिग्री और ECMWF अनुमान 2.2 डिग्री रहा।'
        : 'In Churu validation across January and December 2026, January 12 recorded 2.0 degrees Celsius and ECMWF forecast 2.2 degrees.';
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

  const handleLoadJan12Alert = async () => {
    setAlertsNotice(null);
    try {
      const res = await fetchJsonWithTimeout<{
        alert_outcome?: { created: boolean; deduplicated: boolean; alert: InAppAlert | null };
      }>(`${apiBaseUrl}/api/assessment/churu/historical-demo`, { timeoutMs: 8000 });
      if (res.alert_outcome?.alert) {
        await loadAlerts(alertFilter);
      }
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const handleCreateTestAlert = async () => {
    setAlertsNotice(null);
    try {
      await fetchJsonWithTimeout(`${apiBaseUrl}/api/alerts/test-fixture`, {
        method: 'POST',
        timeoutMs: 6000,
      });
      await loadAlerts(alertFilter);
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const handleToggleRead = async (alert: InAppAlert) => {
    try {
      await fetchJsonWithTimeout(`${apiBaseUrl}/api/alerts/${alert.alert_id}/read`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_read: !alert.is_read }),
        timeoutMs: 6000,
      });
      await loadAlerts(alertFilter);
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const unreadCount = alerts.filter((a) => !a.is_read).length;
  const nonLiveAlerts = alerts.filter((a) => a.data_mode !== 'LIVE');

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
              void loadAlerts(alertFilter);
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

            {/* Large central status card with bell icon + Listen button */}
            <div className="alert-status-hero">
              <div className="alert-bell-circle" aria-hidden="true">
                <svg viewBox="0 0 24 24" className="alert-hero-icon">
                  <path
                    d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4a1.5 1.5 0 0 0-3 0v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"
                    fill="currentColor"
                  />
                </svg>
              </div>
              <h2 className="alert-hero-title">{t.liveStatusDisabled}</h2>
              <p className="muted small" style={{ textAlign: 'center' }}>
                {t.liveStatusExplain}
              </p>
              <div className="alert-meta-grid">
                <div>
                  <span className="small muted">{t.selectedLocationLabel}: </span>
                  <strong className="small">
                    {confirmedLocation ? regionDisplayName() : t.noLocationSelected}
                  </strong>
                </div>
                <div>
                  <span className="small muted">{t.lastCheckedLabel}: </span>
                  <strong className="small">{formatTimeShort(alertsLastCheckedUtc)}</strong>
                </div>
                <div className="small muted">
                  {churuLive ? t.freshnessAvailable : t.freshnessUnavailable}
                </div>
              </div>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleListen()}
              >
                {isSpeaking ? t.stopAudio : t.listen}
              </button>
            </div>

            {/* Compact past-night / historical / test list */}
            <div className="soft-card stack">
              <div className="card-kicker">{t.pastNightAlertsHeading}</div>
              <div className="chip-row">
                {(['ALL', 'REPLAY', 'TEST'] as AlertModeFilter[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`chip-btn ${alertFilter === mode ? 'active' : ''}`}
                    onClick={() => setAlertFilter(mode)}
                  >
                    {mode === 'ALL'
                      ? t.allFilter
                      : mode === 'REPLAY'
                        ? t.historicalFilter
                        : t.testFilter}
                  </button>
                ))}
              </div>
              <div className="btn-row">
                <button
                  type="button"
                  className="btn-secondary compact-btn"
                  onClick={() => void handleLoadJan12Alert()}
                >
                  {t.loadJan12Alert}
                </button>
                <button
                  type="button"
                  className="btn-secondary compact-btn"
                  onClick={() => void handleCreateTestAlert()}
                >
                  {t.createTestAlert}
                </button>
              </div>
              {alertsNotice && <p className="note-box small">{alertsNotice}</p>}
              {nonLiveAlerts.length === 0 ? (
                <p className="muted small">{t.noReplayAlerts}</p>
              ) : (
                <ul className="alert-list">
                  {nonLiveAlerts.map((alert) => {
                    const badge =
                      alert.data_mode === 'REPLAY'
                        ? t.badgeHistorical
                        : alert.data_mode === 'TEST'
                          ? t.badgeTest
                          : t.badgeLive;
                    const headline =
                      alert.data_mode === 'REPLAY'
                        ? t.historicalAlertHeadline
                        : alert.data_mode === 'TEST'
                          ? t.testAlertHeadline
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
                        <div className="badge-row">
                          <span className="pill-mustard">{badge}</span>
                        </div>
                        <p className="alert-title">{headline}</p>
                        <p className="small muted">
                          {locLabel} · {alert.night_window_ist}
                        </p>
                        <button
                          type="button"
                          className="btn-ghost align-start"
                          onClick={() => void handleToggleRead(alert)}
                        >
                          {alert.is_read ? t.markUnread : t.markRead}
                        </button>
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
                          {locations.length === 0 ? (
                            <option value="churu_wmo_42170">
                              {localizeLocationName('churu_wmo_42170', 'Churu', lang)}
                            </option>
                          ) : (
                            locations.map((loc) => (
                              <option key={loc.location_id} value={loc.location_id}>
                                {localizeLocationName(loc.location_id, loc.name, lang)}
                              </option>
                            ))
                          )}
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
                        {weatherError && <div className="note-box">{weatherError}</div>}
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
                        {weatherError && <div className="note-box">{weatherError}</div>}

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
              <ResearchView lang={lang} insights={insights} />
            )}

            {activeTab === 'market' && (
              <section className="screen-stack" aria-labelledby="market-heading">
                <div>
                  <div className="eyebrow">
                    {regionDisplayName()} · {t.navMarket}
                  </div>
                  <h1 id="market-heading" className="page-title">
                    {t.marketTitle}
                  </h1>
                </div>

                {marketLoading && <p className="muted">{t.loadingWeather}</p>}

                {market && !marketLoading && (
                  <div className="stack">
                    {market.prices_retrieved && market.records.length > 0 ? (
                      <>
                        <div className="pill-banner">
                          {market.scope === 'district' && market.requested_district
                            ? t.marketScopeDistrict(
                                localizeDistrictName(
                                  confirmedLocation?.kind === 'pilot'
                                    ? confirmedLocation.locationId
                                    : null,
                                  market.requested_district,
                                  lang
                                )
                              )
                            : t.marketScopeRajasthan}
                        </div>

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
                                <div className="market-crop">
                                  {localizeCropName(rec.crop, lang)}
                                </div>
                                <div className="small muted">{rec.mandi}</div>
                              </div>
                              <div className="market-price">
                                {rec.modal_price} {lang === 'hi' ? t.unitQuintal : rec.unit}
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
