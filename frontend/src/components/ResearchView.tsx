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

const JAN12_MODEL_BARS: { label: string; temp: number }[] = [
  { label: 'JMA', temp: -2.3 },
  { label: 'GEM', temp: -1.6 },
  { label: 'ECMWF', temp: 2.2 },
  { label: 'UKMO', temp: 3.4 },
  { label: 'ARPEGE', temp: 5.3 },
  { label: 'ICON', temp: 6.9 },
  { label: 'GFS', temp: 7.0 },
];

interface Props {
  lang: Lang;
  selectedRegionName: string;
  insights: InsightsResponse | null;
}

export function ResearchView({ lang, selectedRegionName, insights }: Props) {
  const t = COPY[lang];

  if (!insights || !insights.available || !insights.report) {
    return (
      <section className="screen-stack">
        <div className="eyebrow">{t.researchEyebrow}</div>
        <h1 className="research-heading">{t.researchHeading}</h1>
        <p className="research-subheading">{t.researchSubheading}</p>
        <div className="soft-card">
          <p className="muted">{insights?.qualification ?? t.researchEmpty}</p>
        </div>
      </section>
    );
  }

  const jan = insights.report.january_previous_runs_benchmark;
  const dec = insights.report.december_single_runs;
  const jan12Row = jan.rows.find((r) => r.night_date === '2026-01-12');
  const bars = jan12Row
    ? [
        { label: 'JMA', temp: jan12Row.model_preds_c.jma_seamless ?? -2.3 },
        { label: 'GEM', temp: jan12Row.model_preds_c.gem_global ?? -1.6 },
        { label: 'ECMWF', temp: jan12Row.model_preds_c.ecmwf_ifs025 ?? 2.2 },
        { label: 'UKMO', temp: jan12Row.model_preds_c.ukmo_global_deterministic_10km ?? 3.4 },
        { label: 'ARPEGE', temp: jan12Row.model_preds_c.meteofrance_arpege_world ?? 5.3 },
        { label: 'ICON', temp: jan12Row.model_preds_c.icon_global ?? 6.9 },
        { label: 'GFS', temp: jan12Row.model_preds_c.gfs_global ?? 7.0 },
      ]
    : JAN12_MODEL_BARS;

  const minBar = -4;
  const maxBar = 9;
  const barPct = (temp: number) =>
    Math.max(8, Math.min(100, ((temp - minBar) / (maxBar - minBar)) * 100));

  const keyIds = new Set(['ecmwf_ifs025', 'ensemble_median', 'persistence']);

  return (
    <section className="screen-stack">
      <div>
        <div className="eyebrow">{t.researchEyebrow}</div>
        <h1 className="research-heading">{t.researchHeading}</h1>
        <p className="research-subheading">{t.researchSubheading}</p>
      </div>

      {/* Reference-inspired model disagreement comparison card */}
      <div className="research-model-card">
        <div className="row-between">
          <div>
            <div className="research-region">{selectedRegionName}</div>
            <div className="small muted">Churu (WMO 42170) · Jan 12, 2026 case</div>
          </div>
          <span className="pill-uncertain">DISAGREEMENT</span>
        </div>

        <div className="model-bars">
          {bars.map((b) => {
            const isCold = b.temp <= 5.0;
            return (
              <div key={b.label} className="model-bar-row">
                <span className="model-bar-label">{b.label}</span>
                <div className="model-bar-track">
                  <div
                    className={`model-bar-fill ${isCold ? 'bar-cold' : 'bar-warm'}`}
                    style={{ width: `${barPct(b.temp)}%` }}
                  />
                </div>
                <span className={`model-bar-val ${isCold ? 'val-cold' : ''}`}>
                  {b.temp.toFixed(1)}°
                </span>
              </div>
            );
          })}
        </div>

        <p className="research-card-foot">
          Forecasts cross 5.0°C · Observed: 2.0°C (GHCNh) · ECMWF: 2.2°C · No live frost alert sent
        </p>
      </div>

      {/* Highlighted Churu Jan 12 Observed vs Predicted */}
      <div className="soft-card">
        <div className="card-kicker">Churu Jan 12 Observed vs Predicted</div>
        <div className="compare-pair">
          <div>
            <div className="compare-num">2.0°C</div>
            <div className="small muted">Observed (GHCNh 4-hr)</div>
          </div>
          <div>
            <div className="compare-num">2.2°C</div>
            <div className="small muted">ECMWF Forecast</div>
          </div>
          <div>
            <div className="compare-num">3.4°C</div>
            <div className="small muted">7-Model Median</div>
          </div>
        </div>
      </div>

      {/* January 19-night and December 10-night charts separately */}
      <TempComparisonChart
        title={`January Fixed-Lead Benchmark (${jan.valid_nights} nights)`}
        rows={jan.rows}
      />

      <div className="soft-card">
        <div className="card-kicker">January Summary ({jan.valid_nights} nights)</div>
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
            {jan.metrics
              .filter((m) => keyIds.has(m.strategy_id))
              .map((m) => (
                <tr key={m.strategy_id}>
                  <td>{m.display_name}</td>
                  <td>{m.mae_c.toFixed(2)}°C</td>
                  <td>{m.rmse_c.toFixed(2)}°C</td>
                  <td>{m.bias_c >= 0 ? `+${m.bias_c.toFixed(2)}` : m.bias_c.toFixed(2)}°C</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <TempComparisonChart
        title={`December Single Runs (${dec.valid_nights} nights)`}
        rows={dec.rows}
      />

      <div className="soft-card">
        <div className="card-kicker">December Summary ({dec.valid_nights} nights)</div>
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
            {dec.metrics
              .filter((m) => keyIds.has(m.strategy_id))
              .map((m) => (
                <tr key={m.strategy_id}>
                  <td>{m.display_name}</td>
                  <td>{m.mae_c.toFixed(2)}°C</td>
                  <td>{m.rmse_c.toFixed(2)}°C</td>
                  <td>{m.bias_c >= 0 ? `+${m.bias_c.toFixed(2)}` : m.bias_c.toFixed(2)}°C</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <details className="details-box">
        <summary>{t.methodologyTitle}</summary>
        <div className="stack" style={{ marginTop: 8 }}>
          <p className="small muted" style={{ margin: 0 }}>
            {insights.qualification}
          </p>
          <p className="small muted" style={{ margin: 0 }}>
            Overnight window: 18:00–08:00 IST matched at exact UTC synoptic hours (15Z, 18Z, 21Z,
            00Z). 03:00 UTC (08:30 IST) is excluded from primary sampling. The 5.0 °C level is an
            experimental air-temperature proxy, not a crop-level mustard frost threshold.
          </p>
        </div>
      </details>
    </section>
  );
}
