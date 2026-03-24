/**
 * Shared mock data factories for MSW handlers and integration tests.
 *
 * Centralises realistic test data so every integration test uses
 * consistent shapes matching the backend API contracts.
 */

import type {
  Batch,
  BatchDetailResponse,
  ProcessDataPoint,
  BatchGenerationResponse,
  BulkGenerationResponse,
  ScenarioInfo,
  StreamStatusResponse,
  ReportSummary,
  ReportDetail,
  SignatureInfo,
  TiterPredictionResponse,
  ViabilityForecastResponse,
  ImpurityClassificationResponse,
  DownstreamYieldResponse,
  TokenResponse,
  UserInfo,
  BatchComparisonResponse,
} from '@/types';

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------

export const mockTokenResponse: TokenResponse = {
  access_token: 'mock-access-token-abc123',
  refresh_token: 'mock-refresh-token-xyz789',
  token_type: 'bearer',
};

export const mockUser: UserInfo = {
  username: 'testuser',
  roles: ['analyst', 'admin'],
  email: 'test@example.com',
  full_name: 'Test User',
};

export const mockReaderUser: UserInfo = {
  username: 'reader',
  roles: ['reader'],
  email: 'reader@example.com',
  full_name: 'Read Only',
};

// ---------------------------------------------------------------------------
// Batches
// ---------------------------------------------------------------------------

export function makeBatch(overrides: Partial<Batch> = {}): Batch {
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

export const mockBatches: Batch[] = [
  makeBatch({ batch_id: 'BATCH-001', product: 'mAb-A', facility: 'FAC-001' }),
  makeBatch({ batch_id: 'BATCH-002', product: 'mAb-B', facility: 'FAC-002', final_titer_g_l: 3.2, quality_status: 'pending' }),
  makeBatch({ batch_id: 'BATCH-003', product: 'mAb-A', facility: 'FAC-001', is_synthetic: true, generation_scenario: 'normal' }),
];

export function makeBatchDetail(overrides: Partial<BatchDetailResponse> = {}): BatchDetailResponse {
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

export function makeProcessData(batchId = 'BATCH-001'): ProcessDataPoint[] {
  const params = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer'];
  const points: ProcessDataPoint[] = [];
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

// ---------------------------------------------------------------------------
// Batch comparison
// ---------------------------------------------------------------------------

export function makeBatchComparison(batchIds: string[]): BatchComparisonResponse {
  const scores: Record<string, number> = {};
  batchIds.forEach((id) => { scores[id] = Math.random() * 10; });
  return {
    batch_id: batchIds[0],
    reference_batches: batchIds.slice(1),
    aligned_timeseries: {},
    deviation_scores: scores,
    alignment_method: 'batch_day',
  };
}

// ---------------------------------------------------------------------------
// Synthetic data
// ---------------------------------------------------------------------------

export function makeGenerationResponse(overrides: Partial<BatchGenerationResponse> = {}): BatchGenerationResponse {
  return {
    batch_id: 'SYN-001',
    seed_used: 42,
    generation_time_seconds: 2.3,
    record_count: 1200,
    scenario: 'normal',
    ...overrides,
  };
}

export function makeBulkResponse(count = 3): BulkGenerationResponse {
  return {
    batches: Array.from({ length: count }, (_, i) =>
      makeGenerationResponse({ batch_id: `SYN-BULK-${String(i + 1).padStart(3, '0')}`, seed_used: i + 1 }),
    ),
    total_generation_time_seconds: count * 1.1,
  };
}

export const mockScenarios: ScenarioInfo[] = [
  { name: 'normal', description: 'Normal operation', typical_use_case: 'Baseline testing', quality_impact: 'none' },
  { name: 'spc_violation', description: 'SPC violation scenario', typical_use_case: 'Alert testing', quality_impact: 'minor' },
  { name: 'contamination', description: 'Contamination event', typical_use_case: 'Failure mode testing', quality_impact: 'major' },
];

export function makeStreamStatus(overrides: Partial<StreamStatusResponse> = {}): StreamStatusResponse {
  return {
    batch_id: 'STREAM-001',
    is_active: true,
    current_day: 3.5,
    data_points_sent: 302400,
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Reports
// ---------------------------------------------------------------------------

export function makeReport(overrides: Partial<ReportSummary> = {}): ReportSummary {
  return {
    id: 'RPT-001',
    report_type: 'batch',
    batch_id: 'BATCH-001',
    title: 'Batch Report — BATCH-001',
    status: 'completed',
    file_checksum: 'abc123def456',
    generated_by: 'testuser',
    generated_at: '2024-06-16T10:00:00Z',
    ...overrides,
  };
}

export const mockReports: ReportSummary[] = [
  makeReport({ id: 'RPT-001', status: 'completed' }),
  makeReport({ id: 'RPT-002', status: 'signed', batch_id: 'BATCH-002', title: 'Batch Report — BATCH-002' }),
  makeReport({ id: 'RPT-003', status: 'pending', batch_id: 'BATCH-003', title: 'Batch Report — BATCH-003' }),
];

export function makeReportDetail(overrides: Partial<ReportDetail> = {}): ReportDetail {
  return {
    ...makeReport(),
    file_path: '/reports/RPT-001.pdf',
    signatures: [],
    ...overrides,
  };
}

export function makeSignature(overrides: Partial<SignatureInfo> = {}): SignatureInfo {
  return {
    id: 'SIG-001',
    user_id: 'user-001',
    full_name: 'Test Approver',
    role: 'approver',
    meaning: 'Reviewed and approved',
    ip_address: '127.0.0.1',
    signed_at: '2024-06-17T14:00:00Z',
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// Predictions
// ---------------------------------------------------------------------------

export function makeTiterPrediction(overrides: Partial<TiterPredictionResponse> = {}): TiterPredictionResponse {
  return {
    predicted_titer_g_l: 4.2,
    confidence_interval_90: [3.5, 4.9],
    model_version: 'titer-v1.2.0',
    feature_importances: { VCD_peak: 0.35, glucose_consumed: 0.25, pH_mean: 0.15, DO_mean: 0.1, lactate_max: 0.15 },
    ...overrides,
  };
}

export function makeViabilityForecast(overrides: Partial<ViabilityForecastResponse> = {}): ViabilityForecastResponse {
  return {
    batch_id: 'BATCH-001',
    forecast_days: [11, 12, 13, 14],
    predicted_viability_pct: [85, 78, 70, 62],
    lower_bound: [80, 72, 63, 54],
    upper_bound: [90, 84, 77, 70],
    model_version: 'viability-v1.0.0',
    ...overrides,
  };
}

export function makeImpurityClassification(overrides: Partial<ImpurityClassificationResponse> = {}): ImpurityClassificationResponse {
  return {
    batch_id: 'BATCH-001',
    risk_class: 'low',
    probability: 0.85,
    hcp_predicted_ppm: 45,
    aggregates_predicted_pct: 0.8,
    model_version: 'impurity-v1.1.0',
    ...overrides,
  };
}

export function makeDownstreamYield(overrides: Partial<DownstreamYieldResponse> = {}): DownstreamYieldResponse {
  return {
    batch_id: 'BATCH-001',
    predicted_yield_pct: 72.5,
    confidence_interval_90: [65, 80],
    bottleneck_step: 'Protein A chromatography',
    model_version: 'yield-v1.0.0',
    ...overrides,
  };
}
