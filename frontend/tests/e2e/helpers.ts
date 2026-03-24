/**
 * Shared E2E test helpers for Playwright.
 *
 * Provides API route mocking and authentication helpers so that
 * E2E tests run against the Vite dev server with mocked backend responses.
 */

import { type Page, type Route } from '@playwright/test';

// ---------------------------------------------------------------------------
// Mock data (mirrors frontend/src/mocks/data.ts shapes)
// ---------------------------------------------------------------------------

export const MOCK_TOKEN = {
  access_token: 'e2e-access-token',
  refresh_token: 'e2e-refresh-token',
  token_type: 'bearer',
};

export const MOCK_USER = {
  username: 'e2euser',
  roles: ['analyst', 'admin', 'approver'],
  email: 'e2e@example.com',
  full_name: 'E2E Test User',
};

export const MOCK_READER_USER = {
  username: 'reader',
  roles: ['reader'],
  email: 'reader@example.com',
  full_name: 'Read Only User',
};

export function makeBatch(overrides: Record<string, unknown> = {}) {
  return {
    batch_id: 'BATCH-001',
    product: 'mAb-A',
    facility: 'FAC-001',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2024-06-01T00:00:00Z',
    end_date: '2024-06-15T00:00:00Z',
    final_titer_g_l: 4.5,
    final_viability_pct: 90,
    quality_status: 'released',
    created_at: '2024-06-01T00:00:00Z',
    ...overrides,
  };
}

export const MOCK_BATCHES = [
  makeBatch({ batch_id: 'BATCH-001', product: 'mAb-A', facility: 'FAC-001' }),
  makeBatch({ batch_id: 'BATCH-002', product: 'mAb-B', facility: 'FAC-002', final_titer_g_l: 3.2, quality_status: 'pending' }),
  makeBatch({ batch_id: 'BATCH-003', product: 'mAb-A', facility: 'FAC-001', is_synthetic: true, generation_scenario: 'normal' }),
];

export function makeProcessData(batchId = 'BATCH-001') {
  const params = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer'];
  const points: Record<string, unknown>[] = [];
  for (let hour = 0; hour < 24; hour++) {
    const time = new Date(2024, 5, 1, hour).toISOString();
    for (const p of params) {
      points.push({
        time,
        batch_id: batchId,
        parameter_name: p,
        parameter_value: Math.random() * 5 + 1,
        unit: p === 'pH' ? '' : p === 'DO' ? '%' : 'g/L',
      });
    }
  }
  return points;
}

export function makeBatchDetail(overrides: Record<string, unknown> = {}) {
  return {
    batch_id: 'BATCH-001',
    product: 'mAb-A',
    facility: 'FAC-001',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2024-06-01T00:00:00Z',
    end_date: '2024-06-15T00:00:00Z',
    final_titer_g_l: 4.5,
    final_viability_pct: 90,
    quality_status: 'released',
    parameter_stats: {
      pH: { mean: 7.0, std: 0.1, min: 6.8, max: 7.2 },
      DO: { mean: 50, std: 5, min: 30, max: 70 },
      temperature: { mean: 36.5, std: 0.3, min: 36.0, max: 37.0 },
      VCD: { mean: 10, std: 3, min: 0.5, max: 18 },
      titer: { mean: 2.5, std: 1.5, min: 0, max: 4.5 },
    },
    ...overrides,
  };
}

export const MOCK_SCENARIOS = [
  { name: 'normal', description: 'Normal operation', typical_use_case: 'Baseline testing', quality_impact: 'none' },
  { name: 'spc_violation', description: 'SPC violation scenario', typical_use_case: 'Alert testing', quality_impact: 'minor' },
  { name: 'contamination', description: 'Contamination event', typical_use_case: 'Failure mode testing', quality_impact: 'major' },
];

export const MOCK_REPORTS = [
  { id: 'RPT-001', report_type: 'batch', batch_id: 'BATCH-001', title: 'Batch Report — BATCH-001', status: 'completed', file_checksum: 'abc123', generated_by: 'testuser', generated_at: '2024-06-16T10:00:00Z' },
  { id: 'RPT-002', report_type: 'batch', batch_id: 'BATCH-002', title: 'Batch Report — BATCH-002', status: 'signed', file_checksum: 'def456', generated_by: 'testuser', generated_at: '2024-06-17T10:00:00Z' },
  { id: 'RPT-003', report_type: 'batch', batch_id: 'BATCH-003', title: 'Batch Report — BATCH-003', status: 'pending', file_checksum: 'ghi789', generated_by: 'testuser', generated_at: '2024-06-18T10:00:00Z' },
];

// ---------------------------------------------------------------------------
// API route mocking helpers
// ---------------------------------------------------------------------------

function json(data: unknown, status = 200) {
  return { status, contentType: 'application/json', body: JSON.stringify(data) };
}

/** Set up all standard API mocks for an authenticated session. */
export async function mockAllApis(page: Page) {
  // Auth
  await page.route('**/api/v1/auth/login', (route: Route) =>
    route.fulfill(json({ success: true, data: MOCK_TOKEN })),
  );
  await page.route('**/api/v1/auth/logout', (route: Route) =>
    route.fulfill(json({ success: true })),
  );
  await page.route('**/api/v1/auth/refresh', (route: Route) =>
    route.fulfill(json({ success: true, data: { ...MOCK_TOKEN, access_token: 'refreshed-token' } })),
  );
  await page.route('**/api/v1/auth/me', (route: Route) =>
    route.fulfill(json({ success: true, data: MOCK_USER })),
  );

  // Batches
  await page.route('**/api/v1/bioprocess/batches?*', (route: Route) => {
    const url = new URL(route.request().url());
    const pg = Number(url.searchParams.get('page') ?? '1');
    const limit = Number(url.searchParams.get('limit') ?? '25');
    const start = (pg - 1) * limit;
    const paged = MOCK_BATCHES.slice(start, start + limit);
    return route.fulfill(json({ success: true, data: paged, meta: { total: MOCK_BATCHES.length, page: pg, limit } }));
  });

  await page.route('**/api/v1/bioprocess/batches/*/process-data', (route: Route) => {
    const url = route.request().url();
    const match = url.match(/batches\/([^/]+)\/process-data/);
    const batchId = match?.[1] ?? 'BATCH-001';
    return route.fulfill(json({ success: true, data: makeProcessData(batchId) }));
  });

  await page.route(/\/api\/v1\/bioprocess\/batches\/[^/]+$/, (route: Route) => {
    if (route.request().method() === 'DELETE') {
      return route.fulfill(json({ success: true, data: { deleted: true } }));
    }
    const url = route.request().url();
    const match = url.match(/batches\/([^/]+)$/);
    const batchId = match?.[1] ?? 'BATCH-001';
    const batch = MOCK_BATCHES.find((b) => b.batch_id === batchId);
    if (!batch) {
      return route.fulfill(json({ success: false, error: 'Batch not found' }, 404));
    }
    return route.fulfill(json({ success: true, data: makeBatchDetail({ batch_id: batchId, product: batch.product, facility: batch.facility }) }));
  });

  await page.route('**/api/v1/bioprocess/batches/compare', (route: Route) =>
    route.fulfill(json({ success: true, data: { batch_id: 'BATCH-001', reference_batches: ['BATCH-002'], aligned_timeseries: {}, deviation_scores: { 'BATCH-001': 0, 'BATCH-002': 1.5 }, alignment_method: 'batch_day' } })),
  );

  // Synthetic
  await page.route('**/api/v1/synthetic/batches/bulk', (route: Route) =>
    route.fulfill(json({ success: true, data: { batches: [{ batch_id: 'SYN-BULK-001', seed_used: 1, generation_time_seconds: 1.1, record_count: 1200, scenario: 'normal' }, { batch_id: 'SYN-BULK-002', seed_used: 2, generation_time_seconds: 1.2, record_count: 1200, scenario: 'normal' }], total_generation_time_seconds: 2.3 } }, 201)),
  );

  await page.route('**/api/v1/synthetic/batches', (route: Route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill(json({ success: true, data: { batch_id: 'SYN-001', seed_used: 42, generation_time_seconds: 2.3, record_count: 1200, scenario: 'normal' } }, 201));
    }
    return route.continue();
  });

  await page.route('**/api/v1/synthetic/scenarios', (route: Route) =>
    route.fulfill(json({ success: true, data: MOCK_SCENARIOS })),
  );

  await page.route('**/api/v1/synthetic/stream/start', (route: Route) =>
    route.fulfill(json({ success: true, data: { batch_id: 'STREAM-001', is_active: true, current_day: 0, data_points_sent: 0 } }, 201)),
  );

  await page.route('**/api/v1/synthetic/stream/stop', (route: Route) =>
    route.fulfill(json({ success: true, data: { stopped: true } })),
  );

  // Reports
  await page.route('**/api/v1/reports?*', (route: Route) =>
    route.fulfill(json({ success: true, data: MOCK_REPORTS, meta: { total: MOCK_REPORTS.length, page: 1, limit: 25 } })),
  );
  await page.route('**/api/v1/reports', (route: Route) => {
    if (route.request().method() === 'GET') {
      return route.fulfill(json({ success: true, data: MOCK_REPORTS, meta: { total: MOCK_REPORTS.length, page: 1, limit: 25 } }));
    }
    return route.continue();
  });

  await page.route(/\/api\/v1\/reports\/[^/]+\/download/, (route: Route) =>
    route.fulfill({ status: 200, contentType: 'application/pdf', body: Buffer.from('%PDF-mock') }),
  );

  await page.route('**/api/v1/reports/generate', (route: Route) =>
    route.fulfill(json({ success: true, data: { id: 'RPT-NEW', report_type: 'batch', batch_id: 'BATCH-001', title: 'Batch Report — BATCH-001', status: 'pending', file_checksum: 'new123', generated_by: 'e2euser', generated_at: new Date().toISOString(), file_path: '/reports/RPT-NEW.pdf', signatures: [] } })),
  );

  await page.route(/\/api\/v1\/reports\/[^/]+\/sign/, (route: Route) =>
    route.fulfill(json({ success: true, data: { id: 'RPT-001', report_type: 'batch', batch_id: 'BATCH-001', title: 'Batch Report — BATCH-001', status: 'signed', file_checksum: 'abc123', generated_by: 'testuser', generated_at: '2024-06-16T10:00:00Z', file_path: '/reports/RPT-001.pdf', signatures: [{ id: 'SIG-001', user_id: 'user-001', full_name: 'E2E Test User', role: 'approver', meaning: 'Reviewed and approved', ip_address: '127.0.0.1', signed_at: new Date().toISOString() }] } })),
  );

  await page.route(/\/api\/v1\/reports\/[^/]+$/, (route: Route) =>
    route.fulfill(json({ success: true, data: { id: 'RPT-001', report_type: 'batch', batch_id: 'BATCH-001', title: 'Batch Report — BATCH-001', status: 'completed', file_checksum: 'abc123', generated_by: 'testuser', generated_at: '2024-06-16T10:00:00Z', file_path: '/reports/RPT-001.pdf', signatures: [] } })),
  );

  // Predictions
  await page.route('**/api/v1/predict/titer', (route: Route) =>
    route.fulfill(json({ success: true, data: { predicted_titer_g_l: 4.2, confidence_interval_90: [3.5, 4.9], model_version: 'titer-v1.2.0', feature_importances: { VCD_peak: 0.35, glucose_consumed: 0.25 } } })),
  );

  // Audit (fire-and-forget)
  await page.route('**/api/v1/audit/**', (route: Route) =>
    route.fulfill(json({ success: true })),
  );
  await page.route('**/api/v1/audit/events', (route: Route) =>
    route.fulfill(json({ success: true })),
  );
}

/** Log in via the UI login form. */
export async function loginViaUI(page: Page, username = 'e2euser', password = 'password') {
  await page.goto('/login');
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign In' }).click();
  // Wait for redirect to the app shell
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 10_000 });
}

/** Sidebar sub-nav button names mapped to their URL paths. */
const SIDEBAR_NAV: Record<string, string> = {
  '/bioprocess/batches': 'Batches',
  '/bioprocess/synthetic': 'Synthetic Data',
  '/bioprocess/realtime': 'Real-time Monitor',
  '/bioprocess/reports': 'Reports',
  '/bioprocess/predictions': 'Predictions',
  '/bioprocess/comparison': 'Comparison',
  '/bioprocess/training': 'Training',
};

/**
 * Navigate to a Module 1 page via the sidebar sub-nav.
 * Must be called after loginViaUI (user is on /bioprocess).
 */
export async function navigateVia(page: Page, path: string) {
  const label = SIDEBAR_NAV[path];
  if (label) {
    await page.getByRole('button', { name: new RegExp(`^${label}$`, 'i') }).click();
  } else {
    // Fallback: direct navigation (will lose auth on full reload)
    await page.goto(path);
  }
}

/**
 * Login and navigate to a specific URL in one step.
 * Uses page.goto with the target URL, then handles the login redirect,
 * so the app redirects back to the target after login.
 */
export async function loginAndGoTo(page: Page, targetPath: string) {
  // Go to target — will redirect to /login with state
  await page.goto(targetPath);
  await page.waitForURL(/\/login/, { timeout: 10_000 });
  await page.getByLabel('Username').fill('e2euser');
  await page.getByLabel('Password').fill('password');
  await page.getByRole('button', { name: 'Sign In' }).click();
  // Wait for redirect back to target (or /bioprocess if target was /)
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 10_000 });
}
