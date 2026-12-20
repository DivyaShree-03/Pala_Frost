import type { Lang } from '../i18n';

export interface ComparisonRow {
  night_date: string;
  observed_sampled_min_c: number;
  ensemble_median_c: number;
  model_preds_c: Record<string, number>;
}

interface Props {
  title: string;
  rows: ComparisonRow[];
  lang: Lang;
}

export function TempComparisonChart({ title, rows, lang }: Props) {
  if (rows.length === 0) {
    return null;
  }

  const width = 340;
  const height = 165;
  const padL = 32;
  const padR = 12;
  const padT = 16;
  const padB = 26;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;

  const allVals = rows.flatMap((r) => [
    r.observed_sampled_min_c,
    r.model_preds_c.ecmwf_ifs025 ?? r.ensemble_median_c,
    r.ensemble_median_c,
  ]);
  const minT = Math.floor(Math.min(...allVals, 0));
  const maxT = Math.ceil(Math.max(...allVals, 10));
  const spanT = Math.max(1, maxT - minT);

  const xAt = (idx: number) =>
    rows.length === 1 ? padL + innerW / 2 : padL + (idx / (rows.length - 1)) * innerW;
  const yAt = (val: number) => padT + innerH - ((val - minT) / spanT) * innerH;

  const pathFor = (getter: (r: ComparisonRow) => number) =>
    rows
      .map((r, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(getter(r)).toFixed(1)}`)
      .join(' ');

  const y5 = yAt(5);
  const show5Line = 5 >= minT && 5 <= maxT;

  const obsLegend = lang === 'hi' ? 'दर्ज तापमान' : 'Observed';
  const ecmwfLegend = lang === 'hi' ? 'ECMWF' : 'ECMWF';
  const medLegend = lang === 'hi' ? '7-मॉडल मध्यमान' : '7-Model Median';
  const proxyLabel = lang === 'hi' ? '5°C सीमा' : '5°C proxy';

  return (
    <div className="chart-card">
      <div className="chart-title">{title}</div>
      <svg viewBox={`0 0 ${width} ${height}`} className="chart-svg" role="img" aria-label={title}>
        <line x1={padL} y1={padT} x2={padL} y2={height - padB} stroke="#c8c2b4" strokeWidth="1" />
        <line
          x1={padL}
          y1={height - padB}
          x2={width - padR}
          y2={height - padB}
          stroke="#c8c2b4"
          strokeWidth="1"
        />
        {show5Line && (
          <>
            <line
              x1={padL}
              y1={y5}
              x2={width - padR}
              y2={y5}
              stroke="#c88d12"
              strokeWidth="1"
              strokeDasharray="4 3"
            />
            <text x={width - padR - 2} y={y5 - 3} fontSize="8" fill="#8b6007" textAnchor="end">
              {proxyLabel}
            </text>
          </>
        )}
        <text x={padL - 4} y={padT + 6} fontSize="8" fill="#5b574d" textAnchor="end">
          {maxT}°
        </text>
        <text x={padL - 4} y={height - padB} fontSize="8" fill="#5b574d" textAnchor="end">
          {minT}°
        </text>
        <text x={padL} y={height - 8} fontSize="8" fill="#5b574d">
          {rows[0].night_date.slice(5)}
        </text>
        <text x={width - padR} y={height - 8} fontSize="8" fill="#5b574d" textAnchor="end">
          {rows[rows.length - 1].night_date.slice(5)}
        </text>

        <path
          d={pathFor((r) => r.ensemble_median_c)}
          fill="none"
          stroke="#9e8a62"
          strokeWidth="1.6"
          strokeDasharray="3 2"
        />
        <path
          d={pathFor((r) => r.model_preds_c.ecmwf_ifs025 ?? r.ensemble_median_c)}
          fill="none"
          stroke="#2f6ea6"
          strokeWidth="1.8"
        />
        <path
          d={pathFor((r) => r.observed_sampled_min_c)}
          fill="none"
          stroke="#1b5e36"
          strokeWidth="2.2"
        />
        {rows.map((r, i) => (
          <circle
            key={r.night_date}
            cx={xAt(i)}
            cy={yAt(r.observed_sampled_min_c)}
            r="2.4"
            fill="#1b5e36"
          />
        ))}
      </svg>
      <div className="chart-legend">
        <span>
          <i className="dot dot-obs" /> {obsLegend}
        </span>
        <span>
          <i className="dot dot-ecmwf" /> {ecmwfLegend}
        </span>
        <span>
          <i className="dot dot-med" /> {medLegend}
        </span>
      </div>
    </div>
  );
}
