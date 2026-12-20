import { useCallback, useEffect, useRef, useState } from 'react';
import { BottomNav, type PrimaryTab } from './components/BottomNav';
import {
  LocationHeroIllustration,
  MustardCropIllustration,
  StationMapCard,
} from './components/RegionIllustration';
import { ResearchView, type InsightsResponse } from './components/ResearchView';
import { getApiBaseUrl, getDefaultApiBaseUrl, setApiBaseUrl } from './config';
import { COPY, stateHeadline, stateNextStep, stateSummaryNote, type Lang } from './i18n';
import { speakAssessment, stopSpeaking } from './tts';

type AlertModeFilter = 'ALL' | 'LIVE' | 'REPLAY' | 'TEST';
type HomeSourceMode = 'LIVE' | 'REPLAY';
type SubView = 'none' | 'alerts' | 'settings';

interface PilotLocation {
  location_id: string;
  name: string;
  district: string;
  latitude: number;
  longitude: number;
  validation_status: string;
  t06_status: string;
  has_historical_demo: boolean;
  coverage_note: string;
}

interface GpsCheckResult {
  status: 'SUGGEST_CHURU' | 'POOR_ACCURACY' | 'UNSUPPORTED_AREA' | 'INVALID_COORDINATES';
  suggested_location_id: string | null;
  suggested_location_name: string | null;
  requires_confirmation: boolean;
  auto_assigned: boolean;
  message_en: string;
  message_hi: string;
  disclosure: string;
}

interface ModelSummary {
  model_id: string;
  display_name: string;
  full_window_min_c: number;
  sampled_4hr_min_c: number | null;
}

interface AssessmentPayload {
  station_id: string;
  station_name: string;
  wmo_id: string;
  night_date: string;
  night_window_ist: string;
  data_mode: 'LIVE' | 'REPLAY' | 'TEST';
  state: string;
  cold_signal: string;
  agreement: string;
  uncertainty_level: string;
  ecmwf_full_window_min_c: number | null;
  ensemble_median_full_window_min_c: number | null;
  ecmwf_sampled_4hr_min_c: number | null;
  ensemble_median_sampled_4hr_min_c: number | null;
  model_spread_range_c: number | null;
  model_summaries: ModelSummary[];
  fetched_at_utc: string | null;
  threshold_c: number;
  disclosure: string;
}

interface ObservedEvidence {
  ghcnh_sampled_min_c: number | null;
  ogimet_03z_tmin_c: number | null;
}

interface InAppAlert {
  alert_id: string;
  location_name: string;
  night_window_ist: string;
  created_at_utc: string;
  is_read: boolean;
  data_mode: 'LIVE' | 'REPLAY' | 'TEST';
  actionable: boolean;
  headline: string;
  summary: string;
}

interface AssessmentBundle {
  assessment: AssessmentPayload;
  observed_evidence?: ObservedEvidence;
  alert_outcome?: {
    created: boolean;
    deduplicated: boolean;
    alert: InAppAlert | null;
    rejection_reason: string | null;
  };
}

interface MarketRecord {
  crop: string;
  mandi: string;
  modal_price: string | number;
  unit: string;
  reported_date: string;
  source: string;
}

interface MarketResponse {
  commodity: string;
  source_name: string;
  official_url: string;
  status: string;
  http_status: number | null;
  checked_at_utc: string;
  prices_retrieved: boolean;
  records: MarketRecord[];
  message_en: string;
  message_hi: string;
}

async function fetchJsonWithTimeout<T>(
  url: string,
  opts: RequestInit & { timeoutMs?: number; externalSignal?: AbortSignal } = {}
): Promise<T> {
  const { timeoutMs = 8000, externalSignal, ...init } = opts;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  const onAbort = () => controller.abort();
  externalSignal?.addEventListener('abort', onAbort);
  try {
    const res = await fetch(url, { ...init, signal: controller.signal });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
    externalSignal?.removeEventListener('abort', onAbort);
  }
}

function formatTimeShort(iso: string | null): string {
  if (!iso) return '--';
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return iso;
  }
}

export default function App() {
  const [lang, setLang] = useState<Lang>('en');
  const [activeTab, setActiveTab] = useState<PrimaryTab>('home');
  const [subView, setSubView] = useState<SubView>('none');

  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(() => getApiBaseUrl());
  const [draftUrl, setDraftUrl] = useState<string>(() => getApiBaseUrl());
  const [connectionStatus, setConnectionStatus] = useState<'checking' | 'online' | 'offline'>(
    'checking'
  );

  // Screen 1: No auto-assignment of Churu. Starts null until user confirms GPS or picks manually/demo.
  const [locations, setLocations] = useState<PilotLocation[]>([]);
  const [selectedLocationId, setSelectedLocationId] = useState<string | null>(null);
  const [homeMode, setHomeMode] = useState<HomeSourceMode>('LIVE');

  const [gpsStatus, setGpsStatus] = useState<GpsCheckResult | null>(null);
  const [gpsErrorMsg, setGpsErrorMsg] = useState<string | null>(null);
  const [gpsLoading, setGpsLoading] = useState<boolean>(false);

  const [assessmentCache, setAssessmentCache] = useState<Record<string, AssessmentBundle>>({});
  const [assessmentLoading, setAssessmentLoading] = useState<boolean>(false);
  const [assessmentError, setAssessmentError] = useState<string | null>(null);
  const assessmentSeqRef = useRef<number>(0);
  const assessmentAbortRef = useRef<AbortController | null>(null);

  const [ttsNotice, setTtsNotice] = useState<string | null>(null);
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false);

  const [alerts, setAlerts] = useState<InAppAlert[]>([]);
  const [alertFilter, setAlertFilter] = useState<AlertModeFilter>('ALL');
  const [alertsNotice, setAlertsNotice] = useState<string | null>(null);

  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [market, setMarket] = useState<MarketResponse | null>(null);
  const [marketLoading, setMarketLoading] = useState<boolean>(false);

  const t = COPY[lang];

  const probeBackend = useCallback(async (baseUrl: string) => {
    setConnectionStatus('checking');
    try {
      await fetchJsonWithTimeout(`${baseUrl}/health`, { timeoutMs: 5000 });
      setConnectionStatus('online');
    } catch {
      setConnectionStatus('offline');
    }
  }, []);

  const loadLocations = useCallback(async (baseUrl: string) => {
    try {
      const body = await fetchJsonWithTimeout<{ locations: PilotLocation[] }>(
        `${baseUrl}/api/locations`,
        { timeoutMs: 6000 }
      );
      setLocations(body.locations);
    } catch {
      // Offline handled cleanly.
    }
  }, []);

  const loadAlerts = useCallback(async (baseUrl: string, filter: AlertModeFilter = 'ALL') => {
    try {
      const body = await fetchJsonWithTimeout<{ alerts: InAppAlert[] }>(
        `${baseUrl}/api/alerts?mode=${filter}`,
        { timeoutMs: 6000 }
      );
      setAlerts(body.alerts);
    } catch {
      // Offline handled cleanly.
    }
  }, []);

  const loadChuruAssessment = useCallback(
    async (baseUrl: string, mode: HomeSourceMode, forceRefresh = false) => {
      const cacheKey = `churu_wmo_42170:${mode}`;
      if (!forceRefresh && assessmentCache[cacheKey]) {
        setAssessmentError(null);
        return;
      }
      assessmentAbortRef.current?.abort();
      const abortCtrl = new AbortController();
      assessmentAbortRef.current = abortCtrl;
      const reqId = ++assessmentSeqRef.current;

      setAssessmentLoading(true);
      setAssessmentError(null);
      try {
        const path =
          mode === 'REPLAY'
            ? '/api/assessment/churu/historical-demo'
            : `/api/assessment/churu/live${forceRefresh ? '?refresh=true' : ''}`;
        const bundle = await fetchJsonWithTimeout<AssessmentBundle>(`${baseUrl}${path}`, {
          timeoutMs: mode === 'LIVE' ? 12000 : 8000,
          externalSignal: abortCtrl.signal,
        });
        if (reqId !== assessmentSeqRef.current) {
          return;
        }
        setAssessmentCache((prev) => ({ ...prev, [cacheKey]: bundle }));
        setConnectionStatus('online');
        void loadAlerts(baseUrl, alertFilter);
      } catch (err) {
        if (abortCtrl.signal.aborted || reqId !== assessmentSeqRef.current) {
          return;
        }
        setAssessmentError(err instanceof Error ? err.message : t.offlineNotice);
      } finally {
        if (reqId === assessmentSeqRef.current) {
          setAssessmentLoading(false);
        }
      }
    },
    [alertFilter, assessmentCache, loadAlerts, t.offlineNotice]
  );

  const loadInsights = useCallback(async (baseUrl: string) => {
    try {
      const data = await fetchJsonWithTimeout<InsightsResponse>(`${baseUrl}/api/insights/churu`, {
        timeoutMs: 6000,
      });
      setInsights(data);
    } catch {
      // Offline handled cleanly.
    }
  }, []);

  const loadMarket = useCallback(async (baseUrl: string) => {
    setMarketLoading(true);
    try {
      const data = await fetchJsonWithTimeout<MarketResponse>(`${baseUrl}/api/market/mustard`, {
        timeoutMs: 10000,
      });
      setMarket(data);
    } catch {
      setMarket({
        commodity: 'Mustard (सरसों)',
        source_name: 'AGMARKNET',
        official_url: 'https://agmarknet.gov.in/',
        status: 'official_link_unreachable',
        http_status: null,
        checked_at_utc: new Date().toISOString(),
        prices_retrieved: false,
        records: [],
        message_en: t.marketUnavailableBody,
        message_hi: COPY.hi.marketUnavailableBody,
      });
    } finally {
      setMarketLoading(false);
    }
  }, [t.marketUnavailableBody]);

  useEffect(() => {
    void probeBackend(apiBaseUrl);
    void loadLocations(apiBaseUrl);
    void loadAlerts(apiBaseUrl, alertFilter);
    void loadInsights(apiBaseUrl);
  }, [apiBaseUrl, alertFilter, loadAlerts, loadInsights, loadLocations, probeBackend]);

  useEffect(() => {
    if (selectedLocationId === 'churu_wmo_42170') {
      void loadChuruAssessment(apiBaseUrl, homeMode, false);
    } else {
      assessmentAbortRef.current?.abort();
      assessmentSeqRef.current += 1;
      setAssessmentLoading(false);
      setAssessmentError(null);
    }
  }, [apiBaseUrl, homeMode, selectedLocationId, loadChuruAssessment]);

  useEffect(() => {
    if (activeTab === 'market' && !market) {
      void loadMarket(apiBaseUrl);
    }
  }, [activeTab, apiBaseUrl, loadMarket, market]);

  const handleCheckGps = () => {
    setGpsStatus(null);
    setGpsErrorMsg(null);
    if (!('geolocation' in navigator)) {
      setGpsErrorMsg(
        lang === 'hi'
          ? 'इस डिवाइस में GPS उपलब्ध नहीं है। कृपया सूची से क्षेत्र चुनें।'
          : 'GPS is unavailable on this device. Please select your area manually.'
      );
      return;
    }
    setGpsLoading(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const res = await fetchJsonWithTimeout<GpsCheckResult>(
            `${apiBaseUrl}/api/locations/check-gps`,
            {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                latitude: pos.coords.latitude,
                longitude: pos.coords.longitude,
                accuracy_m: pos.coords.accuracy,
              }),
              timeoutMs: 6000,
            }
          );
          setGpsStatus(res);
        } catch {
          setGpsErrorMsg(t.offlineNotice);
        } finally {
          setGpsLoading(false);
        }
      },
      (err) => {
        setGpsLoading(false);
        if (err.code === err.PERMISSION_DENIED) {
          setGpsErrorMsg(
            lang === 'hi'
              ? 'GPS अनुमति अस्वीकृत। कृपया सूची से अपना क्षेत्र चुनें।'
              : 'Location permission denied. Please choose your area manually.'
          );
        } else if (err.code === err.TIMEOUT) {
          setGpsErrorMsg(
            lang === 'hi'
              ? 'GPS समय समाप्त। कृपया सूची से अपना क्षेत्र चुनें।'
              : 'GPS timed out. Please choose your area manually.'
          );
        } else {
          setGpsErrorMsg(
            lang === 'hi'
              ? 'GPS स्थान प्राप्त नहीं हो सका। कृपया सूची से अपना क्षेत्र चुनें।'
              : 'Location unavailable. Please choose your area manually.'
          );
        }
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
    );
  };

  const selectedLocation = locations.find((l) => l.location_id === selectedLocationId) ?? null;
  const currentBundle =
    selectedLocationId === 'churu_wmo_42170'
      ? assessmentCache[`churu_wmo_42170:${homeMode}`] ?? null
      : null;
  const activeAssessment = currentBundle?.assessment ?? null;
  const activeObserved = currentBundle?.observed_evidence ?? null;

  const buildContextualSpeech = (): string => {
    const regionLabel = selectedLocation?.name ?? (lang === 'hi' ? 'राजस्थान क्षेत्र' : 'Rajasthan');

    if (subView === 'alerts') {
      if (alerts.length === 0) {
        return lang === 'hi' ? t.noLiveWarnings : t.noLiveWarnings;
      }
      const top = alerts[0];
      return lang === 'hi'
        ? `${top.location_name}। ${top.headline}। ${top.summary}`
        : `${top.location_name}. ${top.headline}. ${top.summary}`;
    }

    if (activeTab === 'market') {
      if (market?.prices_retrieved && market.records.length > 0) {
        const top = market.records[0];
        return lang === 'hi'
          ? `${regionLabel}। ${top.crop}, मंडी ${top.mandi}, भाव ${top.modal_price} ${top.unit}।`
          : `${regionLabel}. ${top.crop} at ${top.mandi}, modal price ${top.modal_price} ${top.unit}.`;
      }
      return lang === 'hi'
        ? `${regionLabel}। ${t.marketCropName}। ${t.marketUnavailableBody}`
        : `${regionLabel}. ${t.marketCropName}. ${t.marketUnavailableBody}`;
    }

    if (activeTab === 'insights') {
      return lang === 'hi'
        ? 'चूरू में 12 जनवरी 2026 को 2.0 डिग्री सेल्सियस तापमान दर्ज हुआ और ECMWF का अनुमान 2.2 डिग्री था। सभी मॉडल हमेशा सहमत नहीं होते।'
        : 'In Churu on January 12, 2026, observed minimum temperature was 2.0 degrees Celsius and ECMWF forecast 2.2 degrees. Models can disagree, so uncertainty is shown.';
    }

    // Home context
    if (!selectedLocationId) {
      return lang === 'hi'
        ? `${t.initialTitle}। ${t.initialSubtitle}`
        : `${t.initialTitle}. ${t.initialSubtitle}`;
    }
    if (selectedLocationId !== 'churu_wmo_42170' || !activeAssessment) {
      return lang === 'hi'
        ? `${regionLabel}। ${t.unvalidatedTitle}। ${t.unvalidatedBody}`
        : `${regionLabel}. ${t.unvalidatedTitle}. ${t.unvalidatedBody}`;
    }
    const lowTemp =
      activeAssessment.ecmwf_full_window_min_c !== null
        ? activeAssessment.ecmwf_full_window_min_c.toFixed(1)
        : null;
    const headline = stateHeadline(activeAssessment.state, lang);
    const next = stateNextStep(activeAssessment.state, lang);
    return lang === 'hi'
      ? `${activeAssessment.station_name}। ${
          lowTemp ? `न्यूनतम तापमान अनुमान ${lowTemp} डिग्री सेल्सियस। ` : ''
        }${headline}। ${next}`
      : `${activeAssessment.station_name}. ${
          lowTemp ? `Predicted overnight low ${lowTemp} degrees Celsius. ` : ''
        }${headline}. ${next}`;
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

  const handleCreateTestAlert = async () => {
    setAlertsNotice(null);
    try {
      const outcome = await fetchJsonWithTimeout<{ created: boolean }>(
        `${apiBaseUrl}/api/alerts/test-fixture`,
        { method: 'POST', timeoutMs: 6000 }
      );
      setAlertsNotice(
        outcome.created
          ? 'Saved labelled non-actionable test entry.'
          : 'Test entry already exists in inbox.'
      );
      await loadAlerts(apiBaseUrl, alertFilter);
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const handleLoadHistoricalAlert = async () => {
    setAlertsNotice(null);
    try {
      const bundle = await fetchJsonWithTimeout<AssessmentBundle>(
        `${apiBaseUrl}/api/assessment/churu/historical-demo`,
        { timeoutMs: 8000 }
      );
      setAssessmentCache((prev) => ({ ...prev, 'churu_wmo_42170:REPLAY': bundle }));
      if (bundle.alert_outcome?.alert) {
        setAlertsNotice(
          bundle.alert_outcome.created
            ? 'Confirmed: Jan 12 historical entry saved in inbox.'
            : 'Confirmed: Jan 12 historical entry already in inbox.'
        );
        await loadAlerts(apiBaseUrl, alertFilter);
      } else {
        setAlertsNotice(bundle.alert_outcome?.rejection_reason ?? 'Historical entry not created.');
      }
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
      await loadAlerts(apiBaseUrl, alertFilter);
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const handleSaveApiUrl = (event: React.FormEvent) => {
    event.preventDefault();
    const saved = setApiBaseUrl(draftUrl);
    setApiBaseUrlState(saved);
    setDraftUrl(saved);
    setAssessmentCache({});
  };

  const handleResetApiUrl = () => {
    const reset = setApiBaseUrl('');
    setApiBaseUrlState(reset);
    setDraftUrl(reset);
    setAssessmentCache({});
  };

  const unreadCount = alerts.filter((a) => !a.is_read).length;
  const liveAlerts = alerts.filter((a) => a.data_mode === 'LIVE');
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
            className={`icon-circle-btn ${subView === 'alerts' ? 'active' : ''}`}
            aria-label={t.alertsLabel}
            onClick={() => {
              setSubView((v) => (v === 'alerts' ? 'none' : 'alerts'));
              void loadAlerts(apiBaseUrl, alertFilter);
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

          <button
            type="button"
            className={`icon-circle-btn ${subView === 'settings' ? 'active' : ''}`}
            aria-label={t.settingsLabel}
            onClick={() => setSubView((v) => (v === 'settings' ? 'none' : 'settings'))}
          >
            <svg viewBox="0 0 24 24" className="header-icon" aria-hidden="true">
              <path
                d="M19.14 12.94a7.43 7.43 0 0 0 .05-.94c0-.32-.02-.64-.07-.94l2.03-1.58a.5.5 0 0 0 .12-.64l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7.1 7.1 0 0 0-1.62-.94l-.36-2.54a.48.48 0 0 0-.48-.41h-3.84a.48.48 0 0 0-.48.41l-.36 2.54c-.59.24-1.13.56-1.62.94l-2.39-.96a.5.5 0 0 0-.6.22L2.68 8.84a.5.5 0 0 0 .12.64l2.03 1.58c-.05.3-.08.62-.08.94s.03.64.08.94L2.8 14.52a.5.5 0 0 0-.12.64l1.92 3.32a.5.5 0 0 0 .6.22l2.39-.96c.49.38 1.03.7 1.62.94l.36 2.54c.05.24.25.41.48.41h3.84c.23 0 .43-.17.48-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96a.5.5 0 0 0 .6-.22l1.92-3.32a.5.5 0 0 0-.12-.64l-2.01-1.58zM12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2z"
                fill="currentColor"
              />
            </svg>
          </button>
        </div>
      </header>

      <main className="main-content">
        {ttsNotice && (
          <div className="tts-toast" role="status">
            {ttsNotice}
          </div>
        )}

        {subView === 'alerts' && (
          <section className="screen-stack" aria-labelledby="alerts-heading">
            <div className="row-between">
              <h1 id="alerts-heading" className="page-title">
                {t.alertsTitle} ({unreadCount})
              </h1>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setSubView('none')}
              >
                {t.backBtn}
              </button>
            </div>

            <div className="soft-card stack">
              <div className="card-kicker">{t.currentWarningsHeading}</div>
              {liveAlerts.length === 0 ? (
                <p className="muted small">{t.noLiveWarnings}</p>
              ) : (
                liveAlerts.map((a) => (
                  <div key={a.alert_id} className="alert-entry">
                    <strong>{a.headline}</strong>
                    <span className="small muted">{a.night_window_ist}</span>
                  </div>
                ))
              )}
            </div>

            <div className="soft-card stack">
              <div className="row-between">
                <div className="card-kicker">{t.historicalTestHeading}</div>
              </div>
              <div className="chip-row">
                {(['ALL', 'REPLAY', 'TEST'] as AlertModeFilter[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`chip-btn ${alertFilter === mode ? 'active' : ''}`}
                    onClick={() => setAlertFilter(mode)}
                  >
                    {mode === 'REPLAY' ? t.historicalExample : mode}
                  </button>
                ))}
              </div>
              <div className="btn-row">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void handleLoadHistoricalAlert()}
                >
                  {t.loadJan12Alert}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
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
                  {nonLiveAlerts.map((alert) => (
                    <li
                      key={alert.alert_id}
                      className={`alert-entry ${alert.is_read ? 'read' : ''}`}
                    >
                      <div className="badge-row">
                        <span className="pill-mustard">{alert.data_mode}</span>
                        <span className="pill-neutral">NON-ACTIONABLE</span>
                      </div>
                      <p className="alert-title">{alert.headline}</p>
                      <p className="small muted">
                        {alert.location_name} · {alert.night_window_ist}
                      </p>
                      <p className="small">{alert.summary}</p>
                      <button
                        type="button"
                        className="btn-ghost align-start"
                        onClick={() => void handleToggleRead(alert)}
                      >
                        {alert.is_read ? t.markUnread : t.markRead}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
        )}

        {subView === 'settings' && (
          <section className="screen-stack" aria-labelledby="settings-heading">
            <div className="row-between">
              <h1 id="settings-heading" className="page-title">
                {t.settingsTitle}
              </h1>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setSubView('none')}
              >
                {t.backBtn}
              </button>
            </div>
            <div className="soft-card stack">
              <p className="small muted">
                Status: <strong>{connectionStatus}</strong>
              </p>
              <form onSubmit={handleSaveApiUrl} className="url-form">
                <label htmlFor="api-base-url">{t.serviceUrlLabel}</label>
                <input
                  id="api-base-url"
                  type="url"
                  value={draftUrl}
                  onChange={(e) => setDraftUrl(e.target.value)}
                  placeholder={getDefaultApiBaseUrl()}
                  required
                />
                <div className="btn-row">
                  <button type="submit" className="btn-primary">
                    {t.saveTestBtn}
                  </button>
                  <button type="button" className="btn-secondary" onClick={handleResetApiUrl}>
                    {t.resetBtn}
                  </button>
                </div>
              </form>
              <p className="small muted">Active URL: {apiBaseUrl}</p>
            </div>
          </section>
        )}

        {subView === 'none' && activeTab === 'home' && (
          <>
            {!selectedLocationId ? (
              /* Screen 1 — Initial Home (no auto-assigned Churu) */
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
                    onClick={handleCheckGps}
                    disabled={gpsLoading}
                  >
                    {gpsLoading ? t.checkingGps : t.useMyLocation}
                  </button>

                  {gpsErrorMsg && <div className="note-box small">{gpsErrorMsg}</div>}
                  {gpsStatus && (
                    <div className="note-box stack">
                      <p className="small" style={{ margin: 0 }}>
                        {lang === 'hi' ? gpsStatus.message_hi : gpsStatus.message_en}
                      </p>
                      <p className="small muted" style={{ margin: 0 }}>
                        {gpsStatus.disclosure}
                      </p>
                      {gpsStatus.status === 'SUGGEST_CHURU' && gpsStatus.requires_confirmation && (
                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => {
                              setHomeMode('LIVE');
                              setSelectedLocationId('churu_wmo_42170');
                              setGpsStatus(null);
                            }}
                          >
                            {t.confirmChuruBtn}
                          </button>
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => setGpsStatus(null)}
                          >
                            {t.chooseManuallyBtn}
                          </button>
                        </div>
                      )}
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
                          setHomeMode('LIVE');
                          setSelectedLocationId(e.target.value);
                          setGpsStatus(null);
                          setGpsErrorMsg(null);
                        }
                      }}
                    >
                      <option value="">{t.manualPlaceholder}</option>
                      {locations.length === 0 ? (
                        <option value="churu_wmo_42170">Churu (Churu)</option>
                      ) : (
                        locations.map((loc) => (
                          <option key={loc.location_id} value={loc.location_id}>
                            {loc.name} ({loc.district})
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                </div>

                {/* Separate, clearly labelled historical demo option */}
                <div className="demo-entry-card">
                  <div className="card-kicker">{t.historicalEntryTitle}</div>
                  <p className="small muted" style={{ margin: 0 }}>
                    {t.historicalEntryDesc}
                  </p>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setHomeMode('REPLAY');
                      setSelectedLocationId('churu_wmo_42170');
                      setGpsStatus(null);
                      setGpsErrorMsg(null);
                    }}
                  >
                    {t.openHistoricalDemo}
                  </button>
                </div>
              </section>
            ) : (
              /* Screen 2 — Location Confirmed */
              <section className="screen-stack" aria-labelledby="region-heading">
                <div className="region-header">
                  <div>
                    <h1 id="region-heading" className="region-title">
                      {selectedLocation?.name ?? 'Churu'}
                    </h1>
                    <p className="small muted" style={{ margin: 0 }}>
                      {selectedLocation?.district ?? 'Churu'}, Rajasthan
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn-ghost"
                    onClick={() => {
                      setSelectedLocationId(null);
                      setGpsStatus(null);
                    }}
                  >
                    {t.changeLocation}
                  </button>
                </div>

                {selectedLocationId !== 'churu_wmo_42170' ? (
                  <div className="soft-card stack">
                    <h2 className="page-title">{t.unvalidatedTitle}</h2>
                    <p className="muted">{selectedLocation?.coverage_note ?? t.unvalidatedBody}</p>
                    <p className="small">{t.unvalidatedBody}</p>
                    <StationMapCard
                      selectedName={selectedLocation?.name ?? 'Selected area'}
                      latitude={selectedLocation?.latitude ?? 27.5}
                      longitude={selectedLocation?.longitude ?? 75.0}
                      isHistoricalDemo={false}
                    />
                  </div>
                ) : (
                  <>
                    <div className="row-between">
                      <div className="chip-row" role="group" aria-label="Forecast mode">
                        <button
                          type="button"
                          className={`chip-btn ${homeMode === 'LIVE' ? 'active' : ''}`}
                          onClick={() => setHomeMode('LIVE')}
                        >
                          {t.liveTonight}
                        </button>
                        <button
                          type="button"
                          className={`chip-btn ${homeMode === 'REPLAY' ? 'active' : ''}`}
                          onClick={() => setHomeMode('REPLAY')}
                        >
                          {t.historicalExample}
                        </button>
                      </div>
                      {homeMode === 'LIVE' && (
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={() => void loadChuruAssessment(apiBaseUrl, 'LIVE', true)}
                          disabled={assessmentLoading}
                        >
                          {t.refreshForecast}
                        </button>
                      )}
                    </div>

                    {homeMode === 'REPLAY' && (
                      <div className="pill-banner">{t.historicalBanner}</div>
                    )}

                    {assessmentLoading && <p className="muted">{t.loadingWeather}</p>}
                    {assessmentError && (
                      <div className="note-box">{t.offlineNotice}</div>
                    )}

                    {activeAssessment && !assessmentLoading && (
                      <div className="stack">
                        <div
                          className={`assessment-hero ${
                            activeAssessment.state === 'INCOMPLETE_OR_STALE_FORECAST'
                              ? 'tone-warn'
                              : activeAssessment.cold_signal.includes('COLD')
                                ? 'tone-cold'
                                : 'tone-safe'
                          }`}
                        >
                          <div className="temp-display-row">
                            <span className="temp-giant">
                              {activeAssessment.ecmwf_full_window_min_c !== null
                                ? `${activeAssessment.ecmwf_full_window_min_c.toFixed(1)}°C`
                                : '--°C'}
                            </span>
                            <div className="temp-caption">
                              <span>
                                {activeAssessment.data_mode === 'REPLAY'
                                  ? t.historicalNightLabel
                                  : t.liveNightLabel}
                              </span>
                              {activeObserved?.ghcnh_sampled_min_c !== null &&
                                activeObserved?.ghcnh_sampled_min_c !== undefined && (
                                  <span>
                                    {t.observedMinLabel}:{' '}
                                    {activeObserved.ghcnh_sampled_min_c.toFixed(1)}°C
                                  </span>
                                )}
                            </div>
                          </div>

                          <h2 className="assessment-headline">
                            {stateHeadline(activeAssessment.state, lang)}
                          </h2>
                          <p className="small" style={{ margin: 0 }}>
                            {stateSummaryNote(activeAssessment.state, lang)}
                          </p>
                          <p className="small muted" style={{ margin: 0 }}>
                            {t.lastUpdated}: {formatTimeShort(activeAssessment.fetched_at_utc)}
                          </p>
                        </div>

                        <div className="next-step-card">
                          <div className="card-kicker">{t.nextStepTitle}</div>
                          <p className="small" style={{ margin: 0 }}>
                            {stateNextStep(activeAssessment.state, lang)}
                          </p>
                        </div>

                        <details className="details-box">
                          <summary>{t.forecastDetails}</summary>
                          <div className="stack" style={{ marginTop: 8 }}>
                            <p className="small muted" style={{ margin: 0 }}>
                              Full window (6 PM–8 AM IST): ECMWF{' '}
                              {activeAssessment.ecmwf_full_window_min_c?.toFixed(1) ?? '--'}°C ·
                              7-model median{' '}
                              {activeAssessment.ensemble_median_full_window_min_c?.toFixed(1) ??
                                '--'}
                              °C
                            </p>
                            <p className="small muted" style={{ margin: 0 }}>
                              4-timestamp sampled min (15Z,18Z,21Z,00Z): ECMWF{' '}
                              {activeAssessment.ecmwf_sampled_4hr_min_c?.toFixed(1) ?? '--'}°C ·
                              7-model median{' '}
                              {activeAssessment.ensemble_median_sampled_4hr_min_c?.toFixed(1) ??
                                '--'}
                              °C
                            </p>
                            {activeAssessment.model_summaries.length > 0 && (
                              <table className="compact-table">
                                <thead>
                                  <tr>
                                    <th>Model</th>
                                    <th>Overnight min</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {activeAssessment.model_summaries.map((m) => (
                                    <tr key={m.model_id}>
                                      <td>{m.display_name}</td>
                                      <td>{m.full_window_min_c.toFixed(1)}°C</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                            <p className="small muted" style={{ margin: 0 }}>
                              {activeAssessment.disclosure}
                            </p>
                          </div>
                        </details>

                        <StationMapCard
                          selectedName={selectedLocation?.name ?? 'Churu'}
                          latitude={selectedLocation?.latitude ?? 28.25}
                          longitude={selectedLocation?.longitude ?? 74.92}
                          isHistoricalDemo={homeMode === 'REPLAY'}
                        />
                      </div>
                    )}
                  </>
                )}
              </section>
            )}
          </>
        )}

        {subView === 'none' && activeTab === 'insights' && (
          <ResearchView
            lang={lang}
            selectedRegionName={selectedLocation?.name ?? 'Churu, Rajasthan'}
            insights={insights}
          />
        )}

        {subView === 'none' && activeTab === 'market' && (
          <section className="screen-stack" aria-labelledby="market-heading">
            <div>
              <div className="eyebrow">
                {selectedLocation?.name ?? 'Rajasthan'} · {t.navMarket}
              </div>
              <h1 id="market-heading" className="page-title">
                {t.marketTitle}
              </h1>
            </div>

            {marketLoading && <p className="muted">{t.loadingWeather}</p>}

            {market && !marketLoading && (
              <div className="stack">
                {market.prices_retrieved && market.records.length > 0 ? (
                  market.records.slice(0, 10).map((rec, i) => (
                    <div key={`${rec.crop}-${rec.mandi}-${i}`} className="soft-card market-card">
                      <div className="market-card-top">
                        <MustardCropIllustration />
                        <div>
                          <div className="market-crop">{rec.crop}</div>
                          <div className="small muted">{rec.mandi}</div>
                        </div>
                        <div className="market-price">
                          {rec.modal_price} {rec.unit}
                        </div>
                      </div>
                      <div className="small muted">
                        {rec.reported_date} · {rec.source}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="soft-card stack">
                    <div className="market-card-top">
                      <MustardCropIllustration />
                      <div>
                        <div className="market-crop">{t.marketCropName}</div>
                        <div className="small muted">{selectedLocation?.name ?? 'Rajasthan'}</div>
                      </div>
                    </div>
                    <p className="empty-state-title">{t.marketUnavailableTitle}</p>
                    <p className="muted small">
                      {lang === 'hi' ? market.message_hi : market.message_en}
                    </p>
                    <p className="small muted">
                      Source: {market.source_name} · Checked:{' '}
                      {formatTimeShort(market.checked_at_utc)}
                    </p>
                  </div>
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
            )}
          </section>
        )}
      </main>

      <BottomNav
        activeTab={activeTab}
        showSubView={subView !== 'none'}
        lang={lang}
        isSpeaking={isSpeaking}
        onSelectTab={(tab) => {
          setSubView('none');
          setActiveTab(tab);
        }}
        onListen={() => void handleListen()}
      />
    </div>
  );
}
