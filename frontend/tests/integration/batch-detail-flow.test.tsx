/**
 * Integration tests for the Batch Detail page.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * component → hook → API client (Axios) → MSW mock server.
 *
 * Validates: Requirements 13.1, 13.2, 14.1, 24.5
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeAll, afterAll, afterEach } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/server';
import { AuthContext, type AuthContextValue } from '@/core/auth/AuthContext';
import type { ApiResponse } from '@/types';
import { makeBatchDetail, makeProcessData } from '@/mocks/data';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

vi.mock('@/core/api/endpoints/audit', () => ({ logAuditEvent: vi.fn() }));
vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

// Import after vi.mock calls
import BatchDetailPage from '@/modules/module1/pages/BatchDetail';

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
}

const mockAuth: AuthContextValue = {
  user: { username: 'testuser', roles: ['analyst'], email: 'test@example.com' },
  isAuthenticated: true,
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
};

function renderDetail(batchId: string) {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter initialEntries={[`/bioprocess/batches/${batchId}`]}>
          <Routes>
            <Route path="/bioprocess/batches/:batchId" element={<BatchDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe('Batch detail — MSW integration', () => {
  it('loads batch metadata and displays summary cards', async () => {
    const detail = makeBatchDetail({
      batch_id: 'DET-001',
      product: 'mAb-A',
      facility: 'FAC-001',
      final_titer_g_l: 4.5,
      quality_status: 'released',
    });

    server.use(
      http.get('*/api/v1/bioprocess/batches/DET-001', () =>
        HttpResponse.json({ success: true, data: detail } satisfies ApiResponse),
      ),
      http.get('*/api/v1/bioprocess/batches/DET-001/process-data', () =>
        HttpResponse.json({ success: true, data: makeProcessData('DET-001') } satisfies ApiResponse),
      ),
    );

    renderDetail('DET-001');

    await waitFor(() => {
      expect(screen.getByText('DET-001')).toBeInTheDocument();
    });
    expect(screen.getByText('mAb-A')).toBeInTheDocument();
    // quality_status appears in both the Chip and the Quality summary card
    expect(screen.getAllByText('released').length).toBeGreaterThanOrEqual(1);
  });

  it('shows Predict Titer button for in-progress batches', async () => {
    const detail = makeBatchDetail({
      batch_id: 'DET-IP',
      quality_status: 'pending',
      end_date: null,
    });

    server.use(
      http.get('*/api/v1/bioprocess/batches/DET-IP', () =>
        HttpResponse.json({ success: true, data: detail } satisfies ApiResponse),
      ),
      http.get('*/api/v1/bioprocess/batches/DET-IP/process-data', () =>
        HttpResponse.json({ success: true, data: [] } satisfies ApiResponse),
      ),
    );

    renderDetail('DET-IP');

    await waitFor(() => {
      expect(screen.getByText('DET-IP')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /predict titer/i })).toBeInTheDocument();
  });

  it('displays error when batch not found (404)', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches/MISSING', () =>
        HttpResponse.json(
          { success: false, error: 'Batch not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    renderDetail('MISSING');

    await waitFor(() => {
      expect(screen.getByText(/failed to load batch/i)).toBeInTheDocument();
    });
  });

  it('shows process data error independently from batch metadata', async () => {
    const detail = makeBatchDetail({ batch_id: 'DET-PDE' });

    server.use(
      http.get('*/api/v1/bioprocess/batches/DET-PDE', () =>
        HttpResponse.json({ success: true, data: detail } satisfies ApiResponse),
      ),
      http.get('*/api/v1/bioprocess/batches/DET-PDE/process-data', () =>
        HttpResponse.json(
          { success: false, error: 'TimescaleDB timeout' } satisfies ApiResponse,
          { status: 500 },
        ),
      ),
    );

    renderDetail('DET-PDE');

    // Batch metadata should still load
    await waitFor(() => {
      expect(screen.getByText('DET-PDE')).toBeInTheDocument();
    });
    // Process data error shown separately
    await waitFor(() => {
      expect(screen.getByText(/failed to load process data/i)).toBeInTheDocument();
    });
  });

  it('renders process parameter charts when data is available', async () => {
    const detail = makeBatchDetail({ batch_id: 'DET-CHART' });
    const processData = makeProcessData('DET-CHART');

    server.use(
      http.get('*/api/v1/bioprocess/batches/DET-CHART', () =>
        HttpResponse.json({ success: true, data: detail } satisfies ApiResponse),
      ),
      http.get('*/api/v1/bioprocess/batches/DET-CHART/process-data', () =>
        HttpResponse.json({ success: true, data: processData } satisfies ApiResponse),
      ),
    );

    renderDetail('DET-CHART');

    await waitFor(() => {
      expect(screen.getByText('DET-CHART')).toBeInTheDocument();
    });
    // Chart group titles should appear
    await waitFor(() => {
      expect(screen.getByText('Process Parameters')).toBeInTheDocument();
    });
  });
});
