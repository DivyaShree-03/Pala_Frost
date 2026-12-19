import { useCallback, useEffect, useState } from 'react';
import { getApiBaseUrl, getDefaultApiBaseUrl, setApiBaseUrl } from './config';

type TabId = 'home' | 'alerts' | 'market' | 'insights' | 'profile';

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

  useEffect(() => {
    void checkHealth(apiBaseUrl);
  }, [apiBaseUrl, checkHealth]);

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

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-title">
          <span className="brand-name">Pala V2</span>
          <span className="phase-badge">Phase 0 Shell</span>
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
          <section className="card" aria-labelledby="home-heading">
            <h1 id="home-heading">Tonight&apos;s Frost Assessment</h1>
            <p className="empty-state-title">No location or forecast loaded yet.</p>
            <p className="muted">
              Phase 0 foundation only. Location mapping, forecast ingestion, risk thresholds, and
              guidance require approved Phase 1+ protocols before activation.
            </p>
            <dl className="status-grid">
              <div>
                <dt>Selected location</dt>
                <dd>None selected</dd>
              </div>
              <div>
                <dt>Forecast window</dt>
                <dd>Not fetched</dd>
              </div>
              <div>
                <dt>Local backend</dt>
                <dd>
                  {health.kind === 'ok'
                    ? `${health.data.service} (${health.data.database.engine}: ${health.data.database.ok ? 'ready' : 'error'})`
                    : health.kind === 'error'
                      ? `Unreachable (${health.message})`
                      : 'Checking...'}
                </dd>
              </div>
            </dl>
            <button type="button" className="btn-secondary" onClick={() => void checkHealth(apiBaseUrl)}>
              Re-check Backend Health
            </button>
          </section>
        )}

        {activeTab === 'alerts' && (
          <section className="card" aria-labelledby="alerts-heading">
            <h1 id="alerts-heading">Alerts</h1>
            <p className="empty-state-title">No alerts recorded.</p>
            <p className="muted">
              In-app alert eligibility, persistence, and live/replay/test mode isolation are not
              active in Phase 0.
            </p>
          </section>
        )}

        {activeTab === 'market' && (
          <section className="card" aria-labelledby="market-heading">
            <h1 id="market-heading">Market</h1>
            <p className="empty-state-title">No market prices loaded.</p>
            <p className="muted">
              Dated AGMARKNET mustard price data or official market links will be added after
              source verification.
            </p>
          </section>
        )}

        {activeTab === 'insights' && (
          <section className="card" aria-labelledby="insights-heading">
            <h1 id="insights-heading">Insights</h1>
            <p className="empty-state-title">No historical validation runs recorded.</p>
            <p className="muted">
              Matched station-night forecast comparisons will appear here once the historical
              validation protocol is approved.
            </p>
          </section>
        )}

        {activeTab === 'profile' && (
          <section className="card" aria-labelledby="profile-heading">
            <h1 id="profile-heading">Profile &amp; Local Connection</h1>
            <p className="muted">
              Configure the explicit local backend URL for development or USB/LAN device testing. No
              accounts, cloud sync, or background push are used.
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
