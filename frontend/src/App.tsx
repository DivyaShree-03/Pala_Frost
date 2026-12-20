import { useCallback, useEffect, useRef, useState } from 'react';
import { TempComparisonChart, type ComparisonRow } from './components/TempComparisonChart';
import { getApiBaseUrl, getDefaultApiBaseUrl, setApiBaseUrl } from './config';
import { COPY, stateHeadline, stateNextStep, stateSummaryNote, type Lang } from './i18n';
import { speakAssessment, stopSpeaking } from './tts';

type TabId = 'home' | 'market' | 'insights' | 'profile';
type AlertModeFilter = 'ALL' | 'LIVE' | 'REPLAY' | 'TEST';
type HomeSourceMode = 'REPLAY' | 'LIVE';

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
  distance_km: number | null;
  accuracy_m: number | null;
  effective_distance_km: number | null;
  message_en: string;
  message_hi: string;
  disclosure: string;
}

interface ModelSummary {
  model_id: string;
  display_name: string;
  full_window_min_c: number;
  sampled_4hr_min_c: number | null;
  full_window_hours_count: number;
  at_or_below_threshold: boolean;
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
  uncertainty_note: string;
  disclosure: string;
}

interface ObservedEvidence {
  ghcnh_sampled_min_c: number | null;
  ogimet_03z_tmin_c: number | null;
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
  next_step: string;
}

interface StrategyMetric {
  strategy_id: string;
  display_name: string;
  n_valid_nights: number;
  mae_c: number;
  rmse_c: number;
  bias_c: number;
  cold_hits_le_5c: number;
  cold_misses_le_5c: number;
  cold_false_positives_le_5c: number;
}

interface RegimeReport {
  regime: string;
  regime_label: string;
  attempted_nights: number;
  valid_nights: number;
  strongest_model_mae: string;
  weakest_model_mae: string;
  mean_model_spread_range_c: number;
  metrics: StrategyMetric[];
  rows: ComparisonRow[];
}

interface InsightsResponse {
  available: boolean;
  t06_status: string;
  qualification: string;
  report: {
    december_single_runs: RegimeReport;
    january_previous_runs_benchmark: RegimeReport;
  } | null;
}

interface MarketResponse {
  commodity: string;
  source_name: string;
  official_url: string;
  status: string;
  http_status: number | null;
  checked_at_utc: string;
  prices_retrieved: boolean;
  records: Array<Record<string, string | number>>;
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

export default function App() {
  const [lang, setLang] = useState<Lang>('en');
  const [activeTab, setActiveTab] = useState<TabId>('home');
  const [showAlertsModal, setShowAlertsModal] = useState<boolean>(false);

  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(() => getApiBaseUrl());
  const [draftUrl, setDraftUrl] = useState<string>(() => getApiBaseUrl());
  const [connectionStatus, setConnectionStatus] = useState<'checking' | 'online' | 'offline'>(
    'checking'
  );

  const [locations, setLocations] = useState<PilotLocation[]>([]);
  const [selectedLocationId, setSelectedLocationId] = useState<string>('churu_wmo_42170');
  const [gpsStatus, setGpsStatus] = useState<GpsCheckResult | null>(null);
  const [gpsErrorMsg, setGpsErrorMsg] = useState<string | null>(null);
  const [gpsLoading, setGpsLoading] = useState<boolean>(false);

  const [homeMode, setHomeMode] = useState<HomeSourceMode>('REPLAY');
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
      // Keep current/empty list; UI handles offline cleanly.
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
      // Offline state handled gracefully.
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
      // Offline state handled gracefully.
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
        message_en:
          'Unable to verify AGMARKNET right now. Open the official portal when online; no prices are invented.',
        message_hi:
          'अभी AGMARKNET सत्यापित नहीं हो सका। इंटरनेट होने पर आधिकारिक पोर्टल खोलें; कोई नकली भाव नहीं दिखाया गया है।',
      });
    } finally {
      setMarketLoading(false);
    }
  }, []);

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
          ? 'इस डिवाइस में GPS उपलब्ध नहीं है। कृपया सूची से अपना क्षेत्र चुनें।'
          : 'GPS is not supported on this device. Please choose your area manually.'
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
              : 'Location permission denied. Please select your area manually.'
          );
        } else if (err.code === err.TIMEOUT) {
          setGpsErrorMsg(
            lang === 'hi'
              ? 'GPS समय समाप्त। कृपया सूची से अपना क्षेत्र चुनें।'
              : 'GPS timed out. Please select your area manually.'
          );
        } else {
          setGpsErrorMsg(
            lang === 'hi'
              ? 'GPS स्थान प्राप्त नहीं हो सका। कृपया सूची से अपना क्षेत्र चुनें।'
              : 'Location unavailable. Please select your area manually.'
          );
        }
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
    );
  };

  const currentBundle =
    selectedLocationId === 'churu_wmo_42170'
      ? assessmentCache[`churu_wmo_42170:${homeMode}`] ?? null
      : null;
  const activeAssessment = currentBundle?.assessment ?? null;
  const activeObserved = currentBundle?.observed_evidence ?? null;

  const handleListen = async () => {
    setTtsNotice(null);
    if (isSpeaking) {
      await stopSpeaking();
      setIsSpeaking(false);
      return;
    }
    if (!activeAssessment) {
      return;
    }
    const tempVal =
      activeAssessment.ecmwf_full_window_min_c !== null
        ? activeAssessment.ecmwf_full_window_min_c.toFixed(1)
        : null;
    const headline = stateHeadline(activeAssessment.state, lang);
    const next = stateNextStep(activeAssessment.state, lang);
    const spokenText =
      lang === 'hi'
        ? `${activeAssessment.station_name}. ${tempVal ? `रात का अनुमानित न्यूनतम तापमान ${tempVal} डिग्री सेल्सियस। ` : ''}${headline}। ${next}`
        : `${activeAssessment.station_name}. ${tempVal ? `Expected overnight low ${tempVal} degrees Celsius. ` : ''}${headline}. ${next}`;

    setIsSpeaking(true);
    const outcome = await speakAssessment(spokenText, lang);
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
      const outcome = await fetchJsonWithTimeout<{ created: boolean; deduplicated: boolean }>(
        `${apiBaseUrl}/api/alerts/test-fixture`,
        { method: 'POST', timeoutMs: 6000 }
      );
      setAlertsNotice(
        outcome.created
          ? 'Saved labelled non-actionable test alert.'
          : 'Test alert already in inbox (duplicate prevented).'
      );
      await loadAlerts(apiBaseUrl, alertFilter);
    } catch {
      setAlertsNotice(t.offlineNotice);
    }
  };

  const handleConfirmLoadHistoricalAlert = async () => {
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
            ? 'Confirmed: Jan 12 historical cold-signal alert saved in inbox.'
            : 'Confirmed: Jan 12 historical cold-signal alert already in inbox.'
        );
        await loadAlerts(apiBaseUrl, alertFilter);
      } else {
        setAlertsNotice(
          bundle.alert_outcome?.rejection_reason ?? 'Historical alert was not created.'
        );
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

  const selectedLocation = locations.find((l) => l.location_id === selectedLocationId);
  const unreadCount = alerts.filter((a) => !a.is_read).length;

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand-block">
          <span className="brand-mark" aria-hidden="true">
            🌾
          </span>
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
            className="bell-btn"
            aria-label={t.alertsLabel}
            onClick={() => {
              setShowAlertsModal((v) => !v);
              void loadAlerts(apiBaseUrl, alertFilter);
            }}
          >
            <span aria-hidden="true">🔔</span>
            {unreadCount > 0 && <span className="bell-badge">{unreadCount}</span>}
          </button>
        </div>
      </header>

      <main className="main-content">
        {showAlertsModal ? (
          <section className="card stack" aria-labelledby="alerts-heading">
            <div className="row-between">
              <h1 id="alerts-heading">
                {t.alertsLabel} ({unreadCount})
              </h1>
              <button
                type="button"
                className="btn-secondary compact-btn"
                onClick={() => setShowAlertsModal(false)}
              >
                {t.closeAlerts}
              </button>
            </div>

            <div className="chip-row" role="group" aria-label="Filter alerts">
              {(['ALL', 'LIVE', 'REPLAY', 'TEST'] as AlertModeFilter[]).map((mode) => (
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
                onClick={() => void handleConfirmLoadHistoricalAlert()}
              >
                {t.historicalExample} (Jan 12)
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void handleCreateTestAlert()}
              >
                Create Test Alert
              </button>
            </div>

            {alertsNotice && <p className="note-box">{alertsNotice}</p>}

            {alerts.length === 0 ? (
              <p className="muted">No alerts recorded for this filter.</p>
            ) : (
              <ul className="alert-list">
                {alerts.map((alert) => (
                  <li key={alert.alert_id} className={`alert-item ${alert.is_read ? 'read' : ''}`}>
                    <div className="badge-row">
                      <span className="tag tag-mode">{alert.data_mode}</span>
                      <span className="tag">
                        {alert.actionable ? 'ACTIONABLE' : 'NON-ACTIONABLE'}
                      </span>
                    </div>
                    <p className="alert-title">{alert.headline}</p>
                    <p className="muted small">
                      {alert.location_name} • {alert.night_window_ist}
                    </p>
                    <p className="small">{alert.summary}</p>
                    <button
                      type="button"
                      className="btn-secondary compact-btn"
                      onClick={() => void handleToggleRead(alert)}
                    >
                      {alert.is_read ? 'Mark Unread' : 'Mark Read'}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        ) : (
          <>
            {activeTab === 'home' && (
              <div className="stack">
                <section className="card stack" aria-labelledby="location-heading">
                  <div className="row-between">
                    <label htmlFor="location-select" id="location-heading" className="field-label">
                      {t.selectLocation}
                    </label>
                    <button
                      type="button"
                      className="btn-secondary compact-btn"
                      onClick={handleCheckGps}
                      disabled={gpsLoading}
                    >
                      {gpsLoading ? t.checkingGps : t.useGps}
                    </button>
                  </div>

                  <select
                    id="location-select"
                    className="select-input"
                    value={selectedLocationId}
                    onChange={(e) => setSelectedLocationId(e.target.value)}
                  >
                    {locations.length === 0 ? (
                      <option value="churu_wmo_42170">Churu — Churu</option>
                    ) : (
                      locations.map((loc) => (
                        <option key={loc.location_id} value={loc.location_id}>
                          {loc.name} ({loc.district})
                        </option>
                      ))
                    )}
                  </select>

                  {gpsErrorMsg && <p className="note-box">{gpsErrorMsg}</p>}
                  {gpsStatus && (
                    <div className="note-box stack">
                      <p className="small" style={{ margin: 0 }}>
                        {lang === 'hi' ? gpsStatus.message_hi : gpsStatus.message_en}
                      </p>
                      <p className="muted small" style={{ margin: 0 }}>
                        {gpsStatus.disclosure}
                      </p>
                      {gpsStatus.status === 'SUGGEST_CHURU' && gpsStatus.requires_confirmation && (
                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn-primary compact-btn"
                            onClick={() => {
                              setSelectedLocationId('churu_wmo_42170');
                              setGpsStatus(null);
                            }}
                          >
                            {t.confirmArea}
                          </button>
                          <button
                            type="button"
                            className="btn-secondary compact-btn"
                            onClick={() => setGpsStatus(null)}
                          >
                            {t.dismiss}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </section>

                {selectedLocationId !== 'churu_wmo_42170' ? (
                  <section className="card stack">
                    <h2>{t.unvalidatedTitle}</h2>
                    <p className="muted">{selectedLocation?.coverage_note ?? t.unvalidatedBody}</p>
                    <p className="small">{t.unvalidatedBody}</p>
                  </section>
                ) : (
                  <section className="card stack" aria-labelledby="churu-card-title">
                    <div className="row-between">
                      <div className="chip-row" role="group" aria-label="Forecast mode">
                        <button
                          type="button"
                          className={`chip-btn ${homeMode === 'REPLAY' ? 'active' : ''}`}
                          onClick={() => setHomeMode('REPLAY')}
                        >
                          {t.historicalExample}
                        </button>
                        <button
                          type="button"
                          className={`chip-btn ${homeMode === 'LIVE' ? 'active' : ''}`}
                          onClick={() => setHomeMode('LIVE')}
                        >
                          {t.liveTonight}
                        </button>
                      </div>
                      {homeMode === 'LIVE' && (
                        <button
                          type="button"
                          className="btn-secondary compact-btn"
                          onClick={() => void loadChuruAssessment(apiBaseUrl, 'LIVE', true)}
                          disabled={assessmentLoading}
                        >
                          {t.refreshForecast}
                        </button>
                      )}
                    </div>

                    {assessmentLoading && <p className="muted">{t.loadingAssessment}</p>}
                    {assessmentError && (
                      <div className="banner banner-warn">
                        <p className="banner-sub">{t.offlineNotice}</p>
                      </div>
                    )}

                    {activeAssessment && !assessmentLoading && (
                      <div className="stack">
                        <div
                          className={`hero-assessment ${
                            activeAssessment.state === 'INCOMPLETE_OR_STALE_FORECAST'
                              ? 'hero-warn'
                              : activeAssessment.cold_signal.includes('COLD')
                                ? 'hero-cold'
                                : 'hero-ok'
                          }`}
                        >
                          <div className="badge-row">
                            <span className="tag tag-mode">
                              {activeAssessment.data_mode === 'REPLAY'
                                ? t.historicalExample
                                : t.liveTonight}
                            </span>
                            <span className="tag">{activeAssessment.night_date}</span>
                          </div>

                          <div className="temp-hero-row">
                            <div className="temp-big">
                              {activeAssessment.ecmwf_full_window_min_c !== null
                                ? `${activeAssessment.ecmwf_full_window_min_c.toFixed(1)}°C`
                                : '--°C'}
                            </div>
                            <div className="temp-meta">
                              <span>{t.fullWindowLabel}</span>
                              {activeObserved?.ghcnh_sampled_min_c !== null &&
                                activeObserved?.ghcnh_sampled_min_c !== undefined && (
                                  <span>
                                    {t.observedJan12Label}:{' '}
                                    {activeObserved.ghcnh_sampled_min_c.toFixed(1)}°C
                                  </span>
                                )}
                            </div>
                          </div>

                          <h1 id="churu-card-title" className="hero-headline">
                            {stateHeadline(activeAssessment.state, lang)}
                          </h1>
                          <p className="small" style={{ margin: 0 }}>
                            {stateSummaryNote(activeAssessment.state, lang)}
                          </p>
                        </div>

                        <div className="next-step-box">
                          <strong>{t.nextStepTitle}:</strong>{' '}
                          {stateNextStep(activeAssessment.state, lang)}
                        </div>

                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() => void handleListen()}
                          >
                            {isSpeaking ? t.stopAudio : `🔊 ${t.listen}`}
                          </button>
                        </div>

                        {ttsNotice && <div className="banner banner-warn small">{ttsNotice}</div>}

                        <details className="details-box">
                          <summary>{t.details}</summary>
                          <div className="stack" style={{ marginTop: 8 }}>
                            <dl className="status-grid two-col">
                              <div>
                                <dt>{t.fullWindowLabel}</dt>
                                <dd>
                                  ECMWF:{' '}
                                  {activeAssessment.ecmwf_full_window_min_c?.toFixed(1) ?? '--'}°C |
                                  Median:{' '}
                                  {activeAssessment.ensemble_median_full_window_min_c?.toFixed(1) ??
                                    '--'}
                                  °C
                                </dd>
                              </div>
                              <div>
                                <dt>{t.sampledWindowLabel}</dt>
                                <dd>
                                  ECMWF:{' '}
                                  {activeAssessment.ecmwf_sampled_4hr_min_c?.toFixed(1) ?? '--'}°C |
                                  Median:{' '}
                                  {activeAssessment.ensemble_median_sampled_4hr_min_c?.toFixed(1) ??
                                    '--'}
                                  °C
                                </dd>
                              </div>
                            </dl>
                            {activeAssessment.model_summaries.length > 0 && (
                              <table className="compact-table">
                                <thead>
                                  <tr>
                                    <th>Model</th>
                                    <th>18–08 IST</th>
                                    <th>4-ts</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {activeAssessment.model_summaries.map((m) => (
                                    <tr key={m.model_id}>
                                      <td>{m.display_name}</td>
                                      <td>{m.full_window_min_c.toFixed(1)}°C</td>
                                      <td>
                                        {m.sampled_4hr_min_c !== null
                                          ? `${m.sampled_4hr_min_c.toFixed(1)}°C`
                                          : '--'}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                            <p className="muted small" style={{ margin: 0 }}>
                              {activeAssessment.disclosure}
                            </p>
                          </div>
                        </details>
                      </div>
                    )}
                  </section>
                )}
              </div>
            )}

            {activeTab === 'market' && (
              <section className="card stack" aria-labelledby="market-heading">
                <h1 id="market-heading">{t.marketTitle}</h1>
                {marketLoading && <p className="muted">{t.marketChecking}</p>}
                {market && !marketLoading && (
                  <div className="stack">
                    <p className="empty-state-title">{market.commodity}</p>
                    <p className="muted">{lang === 'hi' ? market.message_hi : market.message_en}</p>
                    <a
                      href={market.official_url}
                      target="_blank"
                      rel="noreferrer"
                      className="btn-primary link-btn"
                    >
                      {t.marketOpenOfficial}
                    </a>
                    <p className="muted small">
                      Source: {market.source_name} • Checked: {market.checked_at_utc}
                    </p>
                  </div>
                )}
              </section>
            )}

            {activeTab === 'insights' && (
              <section className="card stack" aria-labelledby="insights-heading">
                <h1 id="insights-heading">{t.insightsTitle}</h1>
                {!insights || !insights.available || !insights.report ? (
                  <p className="muted">{insights?.qualification ?? t.offlineNotice}</p>
                ) : (
                  <div className="stack">
                    <div className="banner banner-cold">
                      <strong>Churu Jan 12 Cold-Night Case:</strong> Observed 2.0°C (GHCNh 4-hr
                      sampled; 1.3°C Ogimet 03Z) vs ECMWF 2.2°C (7-model median 3.4°C).
                    </div>

                    <div className="banner banner-warn">
                      <p className="small" style={{ margin: 0 }}>
                        <strong>Limitations:</strong> {insights.qualification}
                      </p>
                    </div>

                    <TempComparisonChart
                      title="January (19 nights) — Observed vs ECMWF & Median"
                      rows={insights.report.january_previous_runs_benchmark.rows}
                    />

                    <TempComparisonChart
                      title="December (10 nights) — Observed vs ECMWF & Median"
                      rows={insights.report.december_single_runs.rows}
                    />

                    {[
                      insights.report.january_previous_runs_benchmark,
                      insights.report.december_single_runs,
                    ].map((reg) => {
                      const keyIds = new Set([
                        'ecmwf_ifs025',
                        'ensemble_median',
                        'persistence',
                        'gfs_global',
                        'gem_global',
                      ]);
                      return (
                        <div key={reg.regime} className="stack">
                          <h2>{reg.regime_label}</h2>
                          <p className="muted small" style={{ margin: 0 }}>
                            Matched nights: {reg.valid_nights}/{reg.attempted_nights} • Mean
                            7-model spread: {reg.mean_model_spread_range_c.toFixed(2)}°C
                          </p>
                          <table className="compact-table">
                            <thead>
                              <tr>
                                <th>Strategy</th>
                                <th>MAE</th>
                                <th>RMSE</th>
                                <th>Bias</th>
                              </tr>
                            </thead>
                            <tbody>
                              {reg.metrics
                                .filter((m) => keyIds.has(m.strategy_id))
                                .map((m) => (
                                  <tr key={m.strategy_id}>
                                    <td>{m.display_name}</td>
                                    <td>{m.mae_c.toFixed(2)}°C</td>
                                    <td>{m.rmse_c.toFixed(2)}°C</td>
                                    <td>
                                      {m.bias_c >= 0
                                        ? `+${m.bias_c.toFixed(2)}`
                                        : m.bias_c.toFixed(2)}
                                      °C
                                    </td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            )}

            {activeTab === 'profile' && (
              <section className="card stack" aria-labelledby="profile-heading">
                <h1 id="profile-heading">{t.profileTitle}</h1>
                <p className="muted small">
                  Connection status: <strong>{connectionStatus}</strong>
                </p>
                <form onSubmit={handleSaveApiUrl} className="url-form">
                  <label htmlFor="api-base-url">Service URL</label>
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
                      Save &amp; Test
                    </button>
                    <button type="button" className="btn-secondary" onClick={handleResetApiUrl}>
                      Reset Default
                    </button>
                  </div>
                </form>
                <p className="muted small">Active URL: {apiBaseUrl}</p>
              </section>
            )}
          </>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Primary navigation">
        {(
          [
            ['home', t.navHome],
            ['market', t.navMarket],
            ['insights', t.navInsights],
            ['profile', t.navProfile],
          ] as [TabId, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${!showAlertsModal && activeTab === id ? 'active' : ''}`}
            aria-current={!showAlertsModal && activeTab === id ? 'page' : undefined}
            onClick={() => {
              setShowAlertsModal(false);
              setActiveTab(id);
            }}
          >
            {label}
          </button>
        ))}
      </nav>
    </div>
  );
}
