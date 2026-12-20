import { useCallback, useEffect, useState } from 'react';
import { getApiBaseUrl, getDefaultApiBaseUrl, setApiBaseUrl } from './config';

type TabId = 'home' | 'alerts' | 'market' | 'insights' | 'profile';
type AlertModeFilter = 'ALL' | 'LIVE' | 'REPLAY' | 'TEST';
type HomeSourceMode = 'LIVE' | 'REPLAY';

interface HealthPayload {
  status: string;
  service: string;
  phase: string;
  timestamp_utc: string;
  database: {
    engine: string;
    ok: boolean;
    error: string | null;
  };
  cloud: string;
}

type HealthState =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'ok'; data: HealthPayload }
  | { kind: 'error'; message: string };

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

interface ModelSummary {
  model_id: string;
  display_name: string;
  full_window_min_c: number;
  sampled_4hr_min_c: number | null;
  full_window_hours_count: number;
  at_or_below_threshold: boolean;
  init_time_utc: string | null;
  assumed_available_utc: string | null;
}

interface AssessmentPayload {
  station_id: string;
  station_name: string;
  wmo_id: string;
  validation_status: string;
  night_date: string;
  night_window_ist: string;
  data_mode: 'LIVE' | 'REPLAY' | 'TEST';
  state: string;
  cold_signal: string;
  agreement: string;
  uncertainty_level: string;
  models_cross_threshold: boolean;
  ecmwf_full_window_min_c: number | null;
  ensemble_median_full_window_min_c: number | null;
  ecmwf_sampled_4hr_min_c: number | null;
  ensemble_median_sampled_4hr_min_c: number | null;
  model_spread_range_c: number | null;
  model_summaries: ModelSummary[];
  missing_or_stale_reasons: string[];
  fetched_at_utc: string | null;
  forecast_age_hours: number | null;
  headline: string;
  uncertainty_note: string;
  next_step: string;
  threshold_c: number;
  disclosure: string;
  actionable_live_eligible: boolean;
}

interface ObservedEvidence {
  ghcnh_sampled_min_c: number | null;
  ogimet_03z_tmin_c: number | null;
  ogimet_03z_note: string | null;
}

interface InAppAlert {
  alert_id: string;
  logical_key: string;
  location_id: string;
  location_name: string;
  assessment_state: string;
  night_window_ist: string;
  created_at_utc: string;
  is_read: boolean;
  data_mode: 'LIVE' | 'REPLAY' | 'TEST';
  actionable: boolean;
  headline: string;
  summary: string;
  next_step: string;
  source_reference: string;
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

const TABS: { id: TabId; label: string }[] = [
  { id: 'home', label: 'Home' },
  { id: 'alerts', label: 'Alerts' },
  { id: 'market', label: 'Market' },
  { id: 'insights', label: 'Insights' },
  { id: 'profile', label: 'Profile' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>('home');
  const [apiBaseUrl, setApiBaseUrlState] = useState<string>(() => getApiBaseUrl());
  const [draftUrl, setDraftUrl] = useState<string>(() => getApiBaseUrl());
  const [health, setHealth] = useState<HealthState>({ kind: 'idle' });

  const [locations, setLocations] = useState<PilotLocation[]>([]);
  const [selectedLocationId, setSelectedLocationId] = useState<string>('churu_wmo_42170');
  const [homeMode, setHomeMode] = useState<HomeSourceMode>('REPLAY');
  const [assessment, setAssessment] = useState<AssessmentPayload | null>(null);
  const [observedEvidence, setObservedEvidence] = useState<ObservedEvidence | null>(null);
  const [assessmentError, setAssessmentError] = useState<string | null>(null);
  const [assessmentLoading, setAssessmentLoading] = useState<boolean>(false);

  const [alertFilter, setAlertFilter] = useState<AlertModeFilter>('ALL');
  const [alerts, setAlerts] = useState<InAppAlert[]>([]);
  const [alertsMessage, setAlertsMessage] = useState<string | null>(null);

  const [insights, setInsights] = useState<InsightsResponse | null>(null);

  const checkHealth = useCallback(async (baseUrl: string) => {
    setHealth({ kind: 'loading' });
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch(`${baseUrl}/health`, {
        method: 'GET',
        signal: controller.signal,
      });
      if (!response.ok) {
        setHealth({ kind: 'error', message: `Backend returned HTTP ${response.status}.` });
        return;
      }
      const data = (await response.json()) as HealthPayload;
      setHealth({ kind: 'ok', data });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to reach local backend.';
      setHealth({ kind: 'error', message });
    } finally {
      window.clearTimeout(timeout);
    }
  }, []);

  const loadLocations = useCallback(async (baseUrl: string) => {
    try {
      const res = await fetch(`${baseUrl}/api/locations`);
      if (res.ok) {
        const body = (await res.json()) as { locations: PilotLocation[] };
        setLocations(body.locations);
      }
    } catch {
      // Keep empty list on offline/error; Home displays truthful state.
    }
  }, []);

  const loadChuruAssessment = useCallback(
    async (baseUrl: string, mode: HomeSourceMode) => {
      setAssessmentLoading(true);
      setAssessmentError(null);
      try {
        const path =
          mode === 'REPLAY'
            ? '/api/assessment/churu/historical-demo'
            : '/api/assessment/churu/live';
        const res = await fetch(`${baseUrl}${path}`);
        if (!res.ok) {
          const text = await res.text();
          setAssessment(null);
          setObservedEvidence(null);
          setAssessmentError(`HTTP ${res.status}: ${text}`);
          return;
        }
        const data = (await res.json()) as {
          assessment: AssessmentPayload;
          observed_evidence?: ObservedEvidence;
        };
        setAssessment(data.assessment);
        setObservedEvidence(data.observed_evidence ?? null);
      } catch (err) {
        setAssessment(null);
        setObservedEvidence(null);
        setAssessmentError(err instanceof Error ? err.message : 'Failed to load assessment.');
      } finally {
        setAssessmentLoading(false);
      }
    },
    []
  );

  const loadAlerts = useCallback(async (baseUrl: string, filter: AlertModeFilter) => {
    try {
      const res = await fetch(`${baseUrl}/api/alerts?mode=${filter}`);
      if (res.ok) {
        const body = (await res.json()) as { alerts: InAppAlert[] };
        setAlerts(body.alerts);
      }
    } catch {
      // Leave alerts untouched on offline state.
    }
  }, []);

  const loadInsights = useCallback(async (baseUrl: string) => {
    try {
      const res = await fetch(`${baseUrl}/api/insights/churu`);
      if (res.ok) {
        const body = (await res.json()) as InsightsResponse;
        setInsights(body);
      }
    } catch {
      // Leave insights untouched if backend unreachable.
    }
  }, []);

  useEffect(() => {
    void checkHealth(apiBaseUrl);
    void loadLocations(apiBaseUrl);
    void loadInsights(apiBaseUrl);
  }, [apiBaseUrl, checkHealth, loadLocations, loadInsights]);

  useEffect(() => {
    if (selectedLocationId === 'churu_wmo_42170') {
      void loadChuruAssessment(apiBaseUrl, homeMode);
    } else {
      setAssessment(null);
      setObservedEvidence(null);
      setAssessmentError(null);
    }
  }, [apiBaseUrl, homeMode, selectedLocationId, loadChuruAssessment]);

  useEffect(() => {
    if (activeTab === 'alerts') {
      void loadAlerts(apiBaseUrl, alertFilter);
    }
  }, [activeTab, alertFilter, apiBaseUrl, loadAlerts]);

  const handleCreateTestAlert = async () => {
    setAlertsMessage(null);
    try {
      const res = await fetch(`${apiBaseUrl}/api/alerts/test-fixture`, { method: 'POST' });
      if (!res.ok) {
        setAlertsMessage(`Failed to create test fixture alert (HTTP ${res.status}).`);
        return;
      }
      const outcome = (await res.json()) as { created: boolean; deduplicated: boolean };
      setAlertsMessage(
        outcome.created
          ? 'Created labelled non-actionable TEST fixture alert.'
          : 'TEST fixture alert already present (duplicate prevented).'
      );
      await loadAlerts(apiBaseUrl, alertFilter);
    } catch (err) {
      setAlertsMessage(err instanceof Error ? err.message : 'Request failed.');
    }
  };

  const handleLoadHistoricalDemoAlert = async () => {
    setAlertsMessage(null);
    await loadChuruAssessment(apiBaseUrl, 'REPLAY');
    await loadAlerts(apiBaseUrl, alertFilter);
    setAlertsMessage('Loaded Churu 2026-01-12 historical cold-signal replay alert.');
  };

  const handleToggleRead = async (alert: InAppAlert) => {
    try {
      const res = await fetch(`${apiBaseUrl}/api/alerts/${alert.alert_id}/read`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_read: !alert.is_read }),
      });
      if (res.ok) {
        await loadAlerts(apiBaseUrl, alertFilter);
      }
    } catch {
      // Ignore network errors.
    }
  };

  const handleSaveApiUrl = (event: React.FormEvent) => {
    event.preventDefault();
    const saved = setApiBaseUrl(draftUrl);
    setApiBaseUrlState(saved);
    setDraftUrl(saved);
  };

  const handleResetApiUrl = () => {
    const reset = setApiBaseUrl('');
    setApiBaseUrlState(reset);
    setDraftUrl(reset);
  };

  const selectedLocation = locations.find((l) => l.location_id === selectedLocationId);
  const unreadCount = alerts.filter((a) => !a.is_read).length;

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-title">
          <span className="brand-name">Pala V2</span>
          <span className="phase-badge">Phase 2</span>
        </div>
        <div className="health-pill" aria-live="polite">
          {health.kind === 'loading' && 'Checking backend...'}
          {health.kind === 'ok' && `Backend: ${health.data.status}`}
          {health.kind === 'error' && 'Backend: unreachable'}
          {health.kind === 'idle' && 'Backend: not checked'}
        </div>
      </header>

      <main className="main-content">
        {activeTab === 'home' && (
          <div className="stack">
            <section className="card" aria-labelledby="location-heading">
              <h1 id="location-heading">Select Location (Manual)</h1>
              <label htmlFor="location-select" className="field-label">
                Rajasthan Pilot Locations (GPS deferred)
              </label>
              <select
                id="location-select"
                className="select-input"
                value={selectedLocationId}
                onChange={(e) => setSelectedLocationId(e.target.value)}
              >
                {locations.length === 0 ? (
                  <option value="churu_wmo_42170">Churu (WMO 42170)</option>
                ) : (
                  locations.map((loc) => (
                    <option key={loc.location_id} value={loc.location_id}>
                      {loc.name} — {loc.district} (
                      {loc.validation_status === 'preliminary_temp_only'
                        ? 'Preliminary temp validation'
                        : 'Unvalidated'}
                      )
                    </option>
                  ))
                )}
              </select>
              {selectedLocation && <p className="muted small">{selectedLocation.coverage_note}</p>}
            </section>

            {selectedLocationId !== 'churu_wmo_42170' ? (
              <section className="card" aria-labelledby="unvalidated-heading">
                <h2 id="unvalidated-heading">No Assessment Available</h2>
                <p className="empty-state-title">
                  {selectedLocation?.name ?? 'Selected location'} is not validated yet.
                </p>
                <p className="muted">
                  Local observations have not been collected for this pilot site, and Churu&apos;s
                  WMO 42170 validation does not transfer automatically. Select Churu to inspect the
                  available live forecast screening or the January 12 historical case.
                </p>
              </section>
            ) : (
              <section className="card" aria-labelledby="assessment-heading">
                <div className="row-between">
                  <h2 id="assessment-heading">Churu (WMO 42170)</h2>
                  <div className="mode-toggle" role="group" aria-label="Forecast mode">
                    <button
                      type="button"
                      className={`chip-btn ${homeMode === 'REPLAY' ? 'active' : ''}`}
                      onClick={() => setHomeMode('REPLAY')}
                    >
                      Jan 12 Demo
                    </button>
                    <button
                      type="button"
                      className={`chip-btn ${homeMode === 'LIVE' ? 'active' : ''}`}
                      onClick={() => setHomeMode('LIVE')}
                    >
                      Live Tonight
                    </button>
                  </div>
                </div>

                {assessmentLoading && <p className="muted">Loading Churu forecast...</p>}
                {assessmentError && (
                  <div className="banner banner-warn">
                    <strong>Forecast unavailable:</strong> {assessmentError}
                  </div>
                )}

                {assessment && !assessmentLoading && (
                  <div className="stack">
                    <div
                      className={`banner ${
                        assessment.state === 'INCOMPLETE_OR_STALE_FORECAST'
                          ? 'banner-warn'
                          : assessment.cold_signal.includes('COLD')
                            ? 'banner-cold'
                            : 'banner-neutral'
                      }`}
                    >
                      <div className="badge-row">
                        <span className="tag">{assessment.data_mode}</span>
                        <span className="tag">Uncertainty: {assessment.uncertainty_level}</span>
                        <span className="tag">Agreement: {assessment.agreement}</span>
                      </div>
                      <p className="banner-title">{assessment.headline}</p>
                      <p className="banner-sub">{assessment.uncertainty_note}</p>
                    </div>

                    <div className="next-step-box">
                      <strong>Next step:</strong> {assessment.next_step}
                    </div>

                    <dl className="status-grid two-col">
                      <div>
                        <dt>Night window (IST)</dt>
                        <dd>{assessment.night_window_ist}</dd>
                      </div>
                      <div>
                        <dt>Experimental threshold</dt>
                        <dd>&lt;= {assessment.threshold_c.toFixed(1)} °C air temp (screening only)</dd>
                      </div>
                      <div>
                        <dt>ECMWF full window min (18:00–08:00 IST)</dt>
                        <dd>
                          {assessment.ecmwf_full_window_min_c !== null
                            ? `${assessment.ecmwf_full_window_min_c.toFixed(1)} °C`
                            : 'Unavailable'}
                        </dd>
                      </div>
                      <div>
                        <dt>7-model median full window min</dt>
                        <dd>
                          {assessment.ensemble_median_full_window_min_c !== null
                            ? `${assessment.ensemble_median_full_window_min_c.toFixed(1)} °C`
                            : 'Unavailable'}
                        </dd>
                      </div>
                      <div>
                        <dt>ECMWF 4-ts sampled min (15Z,18Z,21Z,00Z)</dt>
                        <dd>
                          {assessment.ecmwf_sampled_4hr_min_c !== null
                            ? `${assessment.ecmwf_sampled_4hr_min_c.toFixed(1)} °C`
                            : 'Unavailable'}
                        </dd>
                      </div>
                      <div>
                        <dt>7-model median 4-ts sampled min</dt>
                        <dd>
                          {assessment.ensemble_median_sampled_4hr_min_c !== null
                            ? `${assessment.ensemble_median_sampled_4hr_min_c.toFixed(1)} °C`
                            : 'Unavailable'}
                        </dd>
                      </div>
                    </dl>

                    {observedEvidence && (
                      <div className="obs-box">
                        <strong>Independent Churu Observations (2026-01-12):</strong> GHCNh 4-hr
                        sampled min = {observedEvidence.ghcnh_sampled_min_c ?? 'N/A'} °C; Ogimet 03Z
                        (08:30 IST) reported min = {observedEvidence.ogimet_03z_tmin_c ?? 'N/A'} °C.
                      </div>
                    )}

                    {assessment.model_summaries.length > 0 && (
                      <details className="details-box">
                        <summary>
                          7-model breakdown (spread:{' '}
                          {assessment.model_spread_range_c !== null
                            ? `${assessment.model_spread_range_c.toFixed(1)} °C`
                            : 'N/A'}
                          )
                        </summary>
                        <table className="compact-table">
                          <thead>
                            <tr>
                              <th>Model</th>
                              <th>Full Window</th>
                              <th>4-ts Sampled</th>
                              <th>&lt;=5°C</th>
                            </tr>
                          </thead>
                          <tbody>
                            {assessment.model_summaries.map((m) => (
                              <tr key={m.model_id}>
                                <td>{m.display_name}</td>
                                <td>{m.full_window_min_c.toFixed(1)} °C</td>
                                <td>
                                  {m.sampled_4hr_min_c !== null
                                    ? `${m.sampled_4hr_min_c.toFixed(1)} °C`
                                    : 'N/A'}
                                </td>
                                <td>{m.at_or_below_threshold ? 'Yes' : 'No'}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </details>
                    )}

                    <p className="muted small">
                      {assessment.disclosure} Fetched: {assessment.fetched_at_utc ?? 'N/A'}.
                    </p>
                  </div>
                )}
              </section>
            )}
          </div>
        )}

        {activeTab === 'alerts' && (
          <section className="card stack" aria-labelledby="alerts-heading">
            <div className="row-between">
              <h1 id="alerts-heading">Alert Inbox ({unreadCount} unread)</h1>
            </div>

            <div className="mode-toggle" role="group" aria-label="Filter alerts by mode">
              {(['ALL', 'LIVE', 'REPLAY', 'TEST'] as AlertModeFilter[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  className={`chip-btn ${alertFilter === mode ? 'active' : ''}`}
                  onClick={() => setAlertFilter(mode)}
                >
                  {mode}
                </button>
              ))}
            </div>

            <div className="btn-row">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void handleLoadHistoricalDemoAlert()}
              >
                Load Jan 12 Historical Demo
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void handleCreateTestAlert()}
              >
                Create Test Alert
              </button>
            </div>

            {alertsMessage && <p className="muted small">{alertsMessage}</p>}

            {alerts.length === 0 ? (
              <p className="empty-state-title">No persisted alerts for filter {alertFilter}.</p>
            ) : (
              <ul className="alert-list">
                {alerts.map((alert) => (
                  <li key={alert.alert_id} className={`alert-item ${alert.is_read ? 'read' : ''}`}>
                    <div className="badge-row">
                      <span className="tag">{alert.data_mode}</span>
                      <span className="tag">
                        {alert.actionable ? 'ACTIONABLE' : 'NON-ACTIONABLE'}
                      </span>
                      <span className="tag">{alert.is_read ? 'Read' : 'Unread'}</span>
                    </div>
                    <p className="alert-title">{alert.headline}</p>
                    <p className="muted small">
                      {alert.location_name} | {alert.night_window_ist} | Created:{' '}
                      {alert.created_at_utc}
                    </p>
                    <p className="small">{alert.summary}</p>
                    <p className="small">
                      <strong>Next step:</strong> {alert.next_step}
                    </p>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => void handleToggleRead(alert)}
                    >
                      {alert.is_read ? 'Mark Unread' : 'Mark Read'}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {activeTab === 'market' && (
          <section className="card" aria-labelledby="market-heading">
            <h1 id="market-heading">Market</h1>
            <p className="empty-state-title">No market prices loaded.</p>
            <p className="muted">
              Dated AGMARKNET mustard price data or official market links are deferred outside Phase
              2.
            </p>
          </section>
        )}

        {activeTab === 'insights' && (
          <section className="card stack" aria-labelledby="insights-heading">
            <h1 id="insights-heading">Validation Insights (Churu WMO 42170)</h1>
            {!insights || !insights.available || !insights.report ? (
              <p className="muted">
                {insights?.qualification ?? 'Phase 1B validation summary not loaded.'}
              </p>
            ) : (
              <div className="stack">
                <div className="banner banner-warn">
                  <strong>T06 Status: {insights.t06_status}</strong>
                  <p className="banner-sub">{insights.qualification}</p>
                </div>

                {[insights.report.december_single_runs, insights.report.january_previous_runs_benchmark].map(
                  (reg) => (
                    <div key={reg.regime} className="stack">
                      <h2>{reg.regime_label}</h2>
                      <p className="muted small">
                        Valid nights: {reg.valid_nights}/{reg.attempted_nights} | Strongest (MAE):{' '}
                        {reg.strongest_model_mae} | Weakest: {reg.weakest_model_mae} | Mean spread:{' '}
                        {reg.mean_model_spread_range_c.toFixed(2)} °C
                      </p>
                      <table className="compact-table">
                        <thead>
                          <tr>
                            <th>Strategy</th>
                            <th>MAE</th>
                            <th>RMSE</th>
                            <th>Bias</th>
                            <th>&lt;=5°C H/M/FP</th>
                          </tr>
                        </thead>
                        <tbody>
                          {reg.metrics.map((m) => (
                            <tr key={m.strategy_id}>
                              <td>{m.display_name}</td>
                              <td>{m.mae_c.toFixed(2)}</td>
                              <td>{m.rmse_c.toFixed(2)}</td>
                              <td>{m.bias_c >= 0 ? `+${m.bias_c.toFixed(2)}` : m.bias_c.toFixed(2)}</td>
                              <td>
                                {m.cold_hits_le_5c}/{m.cold_misses_le_5c}/{m.cold_false_positives_le_5c}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )
                )}
              </div>
            )}
          </section>
        )}

        {activeTab === 'profile' && (
          <section className="card" aria-labelledby="profile-heading">
            <h1 id="profile-heading">Profile &amp; Local Connection</h1>
            <p className="muted">
              Configure the explicit local backend URL for development or USB/LAN device testing. No
              accounts, cloud sync, AWS deployment, or Telegram integration are active.
            </p>
            <form onSubmit={handleSaveApiUrl} className="url-form">
              <label htmlFor="api-base-url">Local API Base URL</label>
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
            <dl className="status-grid">
              <div>
                <dt>Active API URL</dt>
                <dd>{apiBaseUrl}</dd>
              </div>
              <div>
                <dt>Language</dt>
                <dd>English (Hindi copy pending review)</dd>
              </div>
              <div>
                <dt>Cloud boundary</dt>
                <dd>{health.kind === 'ok' ? health.data.cloud : 'empty (local-only)'}</dd>
              </div>
            </dl>
          </section>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Primary navigation">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={`nav-item ${activeTab === tab.id ? 'active' : ''}`}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>
    </div>
  );
}
