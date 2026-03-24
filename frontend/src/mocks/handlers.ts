/**
 * Shared MSW v2 request handlers for integration tests.
 *
 * These handlers return realistic responses matching the backend API
 * contracts. Tests can override individual handlers via server.use().
 */

import { http, HttpResponse } from 'msw';
import type { ApiResponse } from '@/types';
import {
  mockTokenResponse,
  mockUser,
  mockBatches,
  makeBatchDetail,
  makeProcessData,
  makeBatchComparison,
  makeGenerationResponse,
  makeBulkResponse,
  mockScenarios,
  makeStreamStatus,
  mockReports,
  makeReportDetail,
  makeSignature,
  makeTiterPrediction,
  makeViabilityForecast,
  makeImpurityClassification,
  makeDownstreamYield,
} from './data';

// ---------------------------------------------------------------------------
// Auth handlers
// ---------------------------------------------------------------------------

export const authHandlers = [
  http.post('*/api/v1/auth/login', () =>
    HttpResponse.json({
      success: true,
      data: mockTokenResponse,
    } satisfies ApiResponse),
  ),

  http.post('*/api/v1/auth/logout', () =>
    HttpResponse.json({ success: true } satisfies ApiResponse),
  ),

  http.post('*/api/v1/auth/refresh', () =>
    HttpResponse.json({
      success: true,
      data: { ...mockTokenResponse, access_token: 'refreshed-token' },
    } satisfies ApiResponse),
  ),

  http.get('*/api/v1/auth/me', () =>
    HttpResponse.json({
      success: true,
      data: mockUser,
    } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// Batch handlers
// ---------------------------------------------------------------------------

export const batchHandlers = [
  http.get('*/api/v1/bioprocess/batches', ({ request }) => {
    const url = new URL(request.url);
    const page = Number(url.searchParams.get('page') ?? '1');
    const limit = Number(url.searchParams.get('limit') ?? '25');
    const facility = url.searchParams.get('facility');
    const product = url.searchParams.get('product');

    let filtered = [...mockBatches];
    if (facility) filtered = filtered.filter((b) => b.facility === facility);
    if (product) filtered = filtered.filter((b) => b.product === product);

    const start = (page - 1) * limit;
    const paged = filtered.slice(start, start + limit);

    return HttpResponse.json({
      success: true,
      data: paged,
      meta: { total: filtered.length, page, limit },
    } satisfies ApiResponse);
  }),

  http.get('*/api/v1/bioprocess/batches/:batchId/process-data', ({ params }) => {
    const batchId = params.batchId as string;
    return HttpResponse.json({
      success: true,
      data: makeProcessData(batchId),
    } satisfies ApiResponse);
  }),

  http.get('*/api/v1/bioprocess/batches/:batchId', ({ params }) => {
    const batchId = params.batchId as string;
    const batch = mockBatches.find((b) => b.batch_id === batchId);
    if (!batch) {
      return HttpResponse.json(
        { success: false, error: 'Batch not found' } satisfies ApiResponse,
        { status: 404 },
      );
    }
    return HttpResponse.json({
      success: true,
      data: makeBatchDetail({ batch_id: batchId, product: batch.product, facility: batch.facility }),
    } satisfies ApiResponse);
  }),

  http.post('*/api/v1/bioprocess/batches/compare', async ({ request }) => {
    const body = (await request.json()) as { batch_ids: string[] };
    return HttpResponse.json({
      success: true,
      data: makeBatchComparison(body.batch_ids),
    } satisfies ApiResponse);
  }),

  http.delete('*/api/v1/bioprocess/batches/:batchId', () =>
    HttpResponse.json({ success: true, data: { deleted: true } } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// Synthetic data handlers
// ---------------------------------------------------------------------------

export const syntheticHandlers = [
  http.post('*/api/v1/synthetic/batches/bulk', async ({ request }) => {
    const body = (await request.json()) as { count: number };
    return HttpResponse.json(
      { success: true, data: makeBulkResponse(body.count) } satisfies ApiResponse,
      { status: 201 },
    );
  }),

  http.post('*/api/v1/synthetic/batches', () =>
    HttpResponse.json(
      { success: true, data: makeGenerationResponse() } satisfies ApiResponse,
      { status: 201 },
    ),
  ),

  http.get('*/api/v1/synthetic/scenarios', () =>
    HttpResponse.json({
      success: true,
      data: mockScenarios,
    } satisfies ApiResponse),
  ),

  http.post('*/api/v1/synthetic/stream/start', () =>
    HttpResponse.json(
      { success: true, data: makeStreamStatus() } satisfies ApiResponse,
      { status: 201 },
    ),
  ),

  http.post('*/api/v1/synthetic/stream/stop', () =>
    HttpResponse.json({ success: true, data: { stopped: true } } satisfies ApiResponse),
  ),

  http.get('*/api/v1/synthetic/batches/:batchId/status', ({ params }) =>
    HttpResponse.json({
      success: true,
      data: makeStreamStatus({ batch_id: params.batchId as string }),
    } satisfies ApiResponse),
  ),

  http.delete('*/api/v1/synthetic/batches/:batchId', () =>
    HttpResponse.json({ success: true, data: { deleted: true } } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// Report handlers
// ---------------------------------------------------------------------------

export const reportHandlers = [
  http.get('*/api/v1/reports', ({ request }) => {
    const url = new URL(request.url);
    const page = Number(url.searchParams.get('page') ?? '1');
    const limit = Number(url.searchParams.get('limit') ?? '25');
    const status = url.searchParams.get('status');

    let filtered = [...mockReports];
    if (status) filtered = filtered.filter((r) => r.status === status);

    return HttpResponse.json({
      success: true,
      data: filtered.slice((page - 1) * limit, page * limit),
      meta: { total: filtered.length, page, limit },
    } satisfies ApiResponse);
  }),

  http.get('*/api/v1/reports/:reportId', ({ params }) => {
    const id = params.reportId as string;
    return HttpResponse.json({
      success: true,
      data: makeReportDetail({ id }),
    } satisfies ApiResponse);
  }),

  http.post('*/api/v1/reports/generate', async ({ request }) => {
    const body = (await request.json()) as { batch_id: string; report_type: string };
    return HttpResponse.json({
      success: true,
      data: makeReportDetail({
        id: 'RPT-NEW',
        batch_id: body.batch_id,
        report_type: body.report_type as 'batch',
        status: 'pending',
        title: `${body.report_type} Report — ${body.batch_id}`,
      }),
    } satisfies ApiResponse);
  }),

  http.post('*/api/v1/reports/:reportId/sign', ({ params }) => {
    const id = params.reportId as string;
    return HttpResponse.json({
      success: true,
      data: makeReportDetail({
        id,
        status: 'signed',
        signatures: [makeSignature()],
      }),
    } satisfies ApiResponse);
  }),

  http.get('*/api/v1/reports/:reportId/download', () =>
    new HttpResponse(new Blob(['%PDF-mock'], { type: 'application/pdf' }), {
      headers: { 'Content-Type': 'application/pdf' },
    }),
  ),
];

// ---------------------------------------------------------------------------
// Prediction handlers
// ---------------------------------------------------------------------------

export const predictionHandlers = [
  http.post('*/api/v1/predict/titer', () =>
    HttpResponse.json({
      success: true,
      data: makeTiterPrediction(),
    } satisfies ApiResponse),
  ),

  http.post('*/api/v1/predict/viability', () =>
    HttpResponse.json({
      success: true,
      data: makeViabilityForecast(),
    } satisfies ApiResponse),
  ),

  http.post('*/api/v1/predict/impurity', () =>
    HttpResponse.json({
      success: true,
      data: makeImpurityClassification(),
    } satisfies ApiResponse),
  ),

  http.post('*/api/v1/predict/downstream-yield', () =>
    HttpResponse.json({
      success: true,
      data: makeDownstreamYield(),
    } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// Audit handler (fire-and-forget)
// ---------------------------------------------------------------------------

export const auditHandlers = [
  http.post('*/api/v1/audit/events', () =>
    HttpResponse.json({ success: true } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// Health handler
// ---------------------------------------------------------------------------

export const healthHandlers = [
  http.get('*/health', () =>
    HttpResponse.json({
      success: true,
      data: {
        status: 'healthy',
        services: {
          database: { status: 'healthy', latency_ms: 5 },
          redis: { status: 'healthy', latency_ms: 2 },
          kafka: { status: 'degraded', latency_ms: 150 },
        },
        uptime_seconds: 86400,
        version: '1.0.0',
      },
    } satisfies ApiResponse),
  ),
];

// ---------------------------------------------------------------------------
// All handlers combined — use as default for setupServer()
// ---------------------------------------------------------------------------

export const handlers = [
  ...authHandlers,
  ...batchHandlers,
  ...syntheticHandlers,
  ...reportHandlers,
  ...predictionHandlers,
  ...auditHandlers,
  ...healthHandlers,
];
