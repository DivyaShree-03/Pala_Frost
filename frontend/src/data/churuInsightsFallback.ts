import type { InsightsResponse } from '../components/ResearchView';
import t06Report from './t06_validation_report.json';

/** Bundled sanitized Phase 1B Churu WMO 42170 evidence for offline / slow-start fallback. */
export const CHURU_INSIGHTS_FALLBACK: InsightsResponse = {
  available: true,
  t06_status: 'BLOCKED',
  qualification:
    'Preliminary temperature-validation evidence only. T06 remains BLOCKED because December ' +
    'Single Runs use assumed publication delays (4.5–6.0 h) rather than independently verified ' +
    'publication timestamps. Station air temperature does not prove field-level frost accuracy.',
  report: t06Report as InsightsResponse['report'],
};
