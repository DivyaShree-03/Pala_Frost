import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { PILOT_LOCATIONS_FALLBACK } from '../src/data/pilotLocations.ts';
import {
  fetchJsonWithTimeout,
  RequestTimeoutError,
  HttpStatusError,
} from '../src/api.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DATA_DIR = path.resolve(__dirname, '../src/data');

test('PILOT_LOCATIONS_FALLBACK bundles all six pilot locations cleanly', () => {
  assert.equal(PILOT_LOCATIONS_FALLBACK.length, 6);
  assert.deepEqual(
    PILOT_LOCATIONS_FALLBACK.map((l) => l.name),
    ['Churu', 'Bharatpur', 'Fatehpur', 'Harsawa Bara', 'Jhunjhunu', 'Nagaur'],
  );
  assert.deepEqual(
    PILOT_LOCATIONS_FALLBACK.map((l) => l.location_id),
    [
      'churu_wmo_42170',
      'bharatpur_demo',
      'fatehpur_sikar_demo',
      'harsawa_bara_sikar_demo',
      'jhunjhunu_demo',
      'nagaur_demo',
    ],
  );
});

test('Bundled Churu historical evidence preserves Phase 1B data and T06 BLOCKED status', () => {
  const raw = fs.readFileSync(path.join(DATA_DIR, 't06_validation_report.json'), 'utf-8');
  const report = JSON.parse(raw);

  assert.equal(report.station.wmo_id, '42170');
  assert.equal(report.january_previous_runs_benchmark.valid_nights, 19);
  assert.equal(report.december_single_runs.valid_nights, 10);
  assert.ok(Array.isArray(report.january_previous_runs_benchmark.rows));
  assert.ok(report.january_previous_runs_benchmark.rows.length > 0);

  const fallbackSrc = fs.readFileSync(path.join(DATA_DIR, 'churuInsightsFallback.ts'), 'utf-8');
  assert.match(fallbackSrc, /t06_status:\s*'BLOCKED'/);
  assert.match(fallbackSrc, /does not prove field-level frost accuracy/);
  assert.match(fallbackSrc, /available:\s*true/);
});

test('fetchJsonWithTimeout succeeds on slow response, retries transient 503, and fails fast on 404 or timeout', async () => {
  let slowCalls = 0;
  let retryCalls = 0;
  let notFoundCalls = 0;

  const server = http.createServer((req, res) => {
    if (req.url === '/slow') {
      slowCalls += 1;
      setTimeout(() => {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, delay: true }));
      }, 150);
      return;
    }
    if (req.url === '/flaky') {
      retryCalls += 1;
      if (retryCalls === 1) {
        res.writeHead(503, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'cold start' }));
        return;
      }
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ ok: true, attempt: retryCalls }));
      return;
    }
    if (req.url === '/missing') {
      notFoundCalls += 1;
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ detail: 'not found' }));
      return;
    }
    if (req.url === '/hang') {
      setTimeout(() => {
        if (!res.destroyed) {
          res.writeHead(200);
          res.end('{}');
        }
      }, 400);
      return;
    }
  });

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;

  try {
    const slow = await fetchJsonWithTimeout(`${baseUrl}/slow`, {
      timeoutMs: 1000,
      retries: 1,
      retryDelayMs: 20,
    });
    assert.deepEqual(slow, { ok: true, delay: true });
    assert.equal(slowCalls, 1);

    const flaky = await fetchJsonWithTimeout(`${baseUrl}/flaky`, {
      timeoutMs: 1000,
      retries: 1,
      retryDelayMs: 20,
    });
    assert.deepEqual(flaky, { ok: true, attempt: 2 });
    assert.equal(retryCalls, 2);

    await assert.rejects(
      fetchJsonWithTimeout(`${baseUrl}/missing`, {
        timeoutMs: 1000,
        retries: 2,
        retryDelayMs: 20,
      }),
      (err) => err instanceof HttpStatusError && err.status === 404,
    );
    assert.equal(notFoundCalls, 1);

    await assert.rejects(
      fetchJsonWithTimeout(`${baseUrl}/hang`, {
        timeoutMs: 60,
        retries: 1,
        retryDelayMs: 10,
      }),
      (err) => err instanceof RequestTimeoutError,
    );
  } finally {
    server.close();
  }
});
