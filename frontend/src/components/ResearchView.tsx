import { useEffect, useState } from 'react';
import { COPY, type Lang } from '../i18n';
import { TempComparisonChart, type ComparisonRow } from './TempComparisonChart';

export interface StrategyMetric {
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

export interface RegimeReport {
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

export interface InsightsResponse {
  available: boolean;
  t06_status: string;
  qualification: string;
  report: {
    december_single_runs: RegimeReport;
    january_previous_runs_benchmark: RegimeReport;
  } | null;
}

interface Props {
  lang: Lang;
  insights: InsightsResponse | null;
  loading?: boolean;
  isOfflineFallback?: boolean;
  onRetry?: () => void;
  selectedLocationId: string | null;
  selectedLocationName: string;
  hasSelectedLocation: boolean;
}

export function ResearchView({
  lang,
  insights,
  loading = false,
  isOfflineFallback = false,
  onRetry,
  selectedLocationId,
  selectedLocationName,
  hasSelectedLocation,
}: Props) {
  const t = COPY[lang];
  const isChuruSelected = selectedLocationId === 'churu_wmo_42170';
  const [showChuruCaseStudy, setShowChuruCaseStudy] = useState(false);

  useEffect(() => {
    setShowChuruCaseStudy(false);
  }, [selectedLocationId, selectedLocationName]);

  const strategyLabel = (id: string, fallback: string) => {
    if (lang !== 'hi') return fallback;
    if (id === 'ecmwf_ifs025') return 'ECMWF मॉडल';
    if (id === 'ensemble_median') return '7-मॉडल मध्यमान';
    if (id === 'persistence') return 'पिछली रात आधार';
    return fallback;
  };

  if (!isChuruSelected && !showChuruCaseStudy) {
    return (
      <section className="screen-stack" aria-labelledby="research-heading">
        <h1 id="research-heading" className="region-title">
          {hasSelectedLocation ? selectedLocationName : t.noLocationSelected} · {t.navInsights}
        </h1>

        <div className="soft-card stack">
          <h2 className="assessment-headline">{t.researchUnavailableTitle}</h2>
          <p className="muted small">
            {hasSelectedLocation
              ? t.researchUnavailableBody(selectedLocationName)
              : t.researchNoLocationBody}
          </p>
          {insights?.available && insights.report && (
            <button
              type="button"
              className="btn-secondary align-start"
              onClick={() => setShowChuruCaseStudy(true)}
            >
              {t.viewChuruCaseStudy}
            </button>
          )}
        </div>
      </section>
    );
  }

  if (!insights || !insights.available || !insights.report) {
    return (
      <section className="screen-stack" aria-labelledby="research-heading">
        <h1 id="research-heading" className="region-title">
          {t.churuCaseHeading}
        </h1>
        <div className="soft-card stack">
          <p className="muted">{loading ? t.insightsLoading : t.researchEmpty}</p>
          {!loading && onRetry && (
            <button type="button" className="btn-secondary align-start" onClick={onRetry}>
              {t.retryMarketBtn}
            </button>
          )}
        </div>
      </section>
    );
  }

  const jan = insights.report.january_previous_runs_benchmark;
  const dec = insights.report.december_single_runs;
  const keyIds = new Set(['ecmwf_ifs025', 'ensemble_median', 'persistence']);

  return (
    <section className="screen-stack" aria-labelledby="research-heading">
      <div className="row-between">
        <h1 id="research-heading" className="region-title">
          {isChuruSelected
            ? `${selectedLocationName} · ${t.navInsights}`
            : t.churuCaseHeading}
        </h1>
        {!isChuruSelected && showChuruCaseStudy && (
          <button
            type="button"
            className="btn-ghost"
            onClick={() => setShowChuruCaseStudy(false)}
          >
            {t.backBtn}
          </button>
        )}
      </div>

      {isOfflineFallback && (
        <div className="row-between">
          <p className="market-scope-note">{t.insightsOfflineNotice}</p>
          {onRetry && (
            <button type="button" className="btn-ghost" onClick={onRetry}>
              {t.retryMarketBtn}
            </button>
          )}
        </div>
      )}

      {/* Observed vs Predicted Summary (Churu WMO 42170 only) */}
      <div className="soft-card">
        <div className="card-kicker">{t.jan12CompareTitle}</div>
        <div className="compare-pair">
          <div>
            <div className="compare-num">2.0°C</div>
            <div className="small muted">{t.observedLabel}</div>
          </div>
          <div>
            <div className="compare-num">2.2°C</div>
            <div className="small muted">{t.ecmwfLabel}</div>
          </div>
          <div>
            <div className="compare-num">3.4°C</div>
            <div className="small muted">{t.medianLabel}</div>
          </div>
        </div>
      </div>

      {/* January 19-night chart & table */}
      <TempComparisonChart
        title={t.janChartTitle(jan.valid_nights)}
        rows={jan.rows}
        lang={lang}
      />

      <div className="soft-card">
        <div className="card-kicker">{t.janTableTitle(jan.valid_nights)}</div>
        <table className="compact-table">
          <thead>
            <tr>
              <th>{t.colStrategy}</th>
              <th>{t.colMae}</th>
              <th>{t.colRmse}</th>
              <th>{t.colBias}</th>
            </tr>
          </thead>
          <tbody>
            {jan.metrics
              .filter((m) => keyIds.has(m.strategy_id))
              .map((m) => (
                <tr key={m.strategy_id}>
                  <td>{strategyLabel(m.strategy_id, m.display_name)}</td>
                  <td>{m.mae_c.toFixed(2)}°C</td>
                  <td>{m.rmse_c.toFixed(2)}°C</td>
                  <td>{m.bias_c >= 0 ? `+${m.bias_c.toFixed(2)}` : m.bias_c.toFixed(2)}°C</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      {/* December 10-night chart & table */}
      <TempComparisonChart
        title={t.decChartTitle(dec.valid_nights)}
        rows={dec.rows}
        lang={lang}
      />

      <div className="soft-card">
        <div className="card-kicker">{t.decTableTitle(dec.valid_nights)}</div>
        <table className="compact-table">
          <thead>
            <tr>
              <th>{t.colStrategy}</th>
              <th>{t.colMae}</th>
              <th>{t.colRmse}</th>
              <th>{t.colBias}</th>
            </tr>
          </thead>
          <tbody>
            {dec.metrics
              .filter((m) => keyIds.has(m.strategy_id))
              .map((m) => (
                <tr key={m.strategy_id}>
                  <td>{strategyLabel(m.strategy_id, m.display_name)}</td>
                  <td>{m.mae_c.toFixed(2)}°C</td>
                  <td>{m.rmse_c.toFixed(2)}°C</td>
                  <td>{m.bias_c >= 0 ? `+${m.bias_c.toFixed(2)}` : m.bias_c.toFixed(2)}°C</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      {/* Concise source attribution & validation limitation note */}
      <div className="note-box small muted">
        {t.insightsSourceNote}
      </div>
    </section>
  );
}
