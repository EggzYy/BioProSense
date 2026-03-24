/**
 * Integration tests for the Batch Comparison page.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * component → hook → API client (Axios) → MSW mock server.
 *
 * Validates: Requirements 13.3-13.9, 24.5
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
import BatchComparisonPage from '@/modules/module1/pages/BatchComparison';

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
}

const mockAuth: AuthContextValue = {
  user: { username: 'analyst1', roles: ['analyst'], email: 'a@example.com' },
  isAuthenticated: true,
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
};

/**
 * The BatchComparison component reads batch IDs from URL search params
 * (?batches=ID1,ID2), NOT from the Zustand store.
 */
function renderComparison(batchIds: string[]) {
  const qc = createQueryClient();
  const searchParams = batchIds.length > 0 ? `?batches=${batchIds.join(',')}` : '';
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter initialEntries={[`/bioprocess/batches/compare${searchParams}`]}>
          <Routes>
            <Route path="/bioprocess/batches/compare" element={<BatchComparisonPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe('Batch comparison — MSW integration', () => {
  it('loads comparison data for selected batches', async () => {
    const ids = ['CMP-001', 'CMP-002'];

    server.use(
      // Batch detail endpoints for each batch
      ...ids.map((id) =>
        http.get(`*/api/v1/bioprocess/batches/${id}`, () =>
          HttpResponse.json({
            success: true,
            data: makeBatchDetail({ batch_id: id }),
          } satisfies ApiResponse),
        ),
      ),
      // Process data for each batch
      ...ids.map((id) =>
        http.get(`*/api/v1/bioprocess/batches/${id}/process-data`, () =>
          HttpResponse.json({
            success: true,
            data: makeProcessData(id),
          } satisfies ApiResponse),
        ),
      ),
    );

    renderComparison(ids);

    // CMP-001 appears in both the Chip and the Golden Batch selector
    await waitFor(() => {
      expect(screen.getAllByText('CMP-001').length).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getAllByText('CMP-002').length).toBeGreaterThanOrEqual(1);
  });

  it('handles batch data fetch error', async () => {
    const ids = ['ERR-001', 'ERR-002'];

    server.use(
      ...ids.map((id) =>
        http.get(`*/api/v1/bioprocess/batches/${id}`, () =>
          HttpResponse.json(
            { success: false, error: 'Server error' } satisfies ApiResponse,
            { status: 500 },
          ),
        ),
      ),
      ...ids.map((id) =>
        http.get(`*/api/v1/bioprocess/batches/${id}/process-data`, () =>
          HttpResponse.json(
            { success: false, error: 'Server error' } satisfies ApiResponse,
            { status: 500 },
          ),
        ),
      ),
    );

    renderComparison(ids);

    await waitFor(() => {
      expect(screen.getByText(/failed to load comparison/i)).toBeInTheDocument();
    });
  });

  it('shows warning when fewer than 2 batches are selected', async () => {
    renderComparison([]);

    await waitFor(() => {
      expect(screen.getByText(/select at least 2 batches/i)).toBeInTheDocument();
    });
  });
});
