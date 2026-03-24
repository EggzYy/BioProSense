/**
 * Integration tests for the Predictions page.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * component → hook → API client (Axios) → MSW mock server.
 *
 * Validates: Requirements 14.1-14.10, 24.5
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeAll, afterAll, afterEach } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/server';
import { AuthContext, type AuthContextValue } from '@/core/auth/AuthContext';
import type { ApiResponse } from '@/types';
import { makeBatch, makeBatchDetail, makeTiterPrediction } from '@/mocks/data';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

vi.mock('@/core/api/endpoints/audit', () => ({ logAuditEvent: vi.fn() }));

// Import after vi.mock calls
import PredictionsPage from '@/modules/module1/pages/Predictions';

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

function renderPredictions(batchId?: string) {
  const qc = createQueryClient();
  const initialEntry = batchId
    ? `/bioprocess/predictions?batch=${batchId}`
    : '/bioprocess/predictions';
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={mockAuth}>
        <MemoryRouter initialEntries={[initialEntry]}>
          <Routes>
            <Route path="/bioprocess/predictions" element={<PredictionsPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe('Predictions page — MSW integration', () => {
  it('shows batch selector when no batch is specified', async () => {
    // Provide batch list for the autocomplete
    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json({
          success: true,
          data: [makeBatch({ batch_id: 'PRED-B1' })],
          meta: { total: 1, page: 1, limit: 100 },
        } satisfies ApiResponse),
      ),
    );

    renderPredictions();

    await waitFor(() => {
      expect(screen.getByText(/select a batch/i)).toBeInTheDocument();
    });
  });

  it('loads batch detail and shows prediction tabs when batch is specified', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches/PRED-B1', () =>
        HttpResponse.json({
          success: true,
          data: makeBatchDetail({ batch_id: 'PRED-B1', product: 'mAb-A' }),
        } satisfies ApiResponse),
      ),
    );

    renderPredictions('PRED-B1');

    await waitFor(() => {
      expect(screen.getByText(/predictions — PRED-B1/i)).toBeInTheDocument();
    });
    // Tabs should be visible
    expect(screen.getByRole('tab', { name: /titer/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /viability/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /impurity/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /downstream yield/i })).toBeInTheDocument();
  });

  it('displays error when batch not found', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches/MISSING', () =>
        HttpResponse.json(
          { success: false, error: 'Batch not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    renderPredictions('MISSING');

    await waitFor(() => {
      expect(screen.getByText(/failed to load batch/i)).toBeInTheDocument();
    });
  });

  it('submits titer prediction and displays result from API', async () => {
    const prediction = makeTiterPrediction({ predicted_titer_g_l: 5.1 });

    server.use(
      http.get('*/api/v1/bioprocess/batches/PRED-T1', () =>
        HttpResponse.json({
          success: true,
          data: makeBatchDetail({ batch_id: 'PRED-T1' }),
        } satisfies ApiResponse),
      ),
      http.post('*/api/v1/predict/titer', () =>
        HttpResponse.json({
          success: true,
          data: prediction,
        } satisfies ApiResponse),
      ),
    );

    const user = userEvent.setup();
    renderPredictions('PRED-T1');

    // Wait for page to load
    await waitFor(() => {
      expect(screen.getByText(/predictions — PRED-T1/i)).toBeInTheDocument();
    });

    // The titer tab should be active by default — look for a predict/submit button
    const predictBtn = await screen.findByRole('button', { name: /predict/i });
    await user.click(predictBtn);

    // Should display the predicted value
    await waitFor(() => {
      expect(screen.getByText(/5\.1/)).toBeInTheDocument();
    });
  });

  it('handles prediction API error gracefully', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches/PRED-ERR', () =>
        HttpResponse.json({
          success: true,
          data: makeBatchDetail({ batch_id: 'PRED-ERR' }),
        } satisfies ApiResponse),
      ),
      http.post('*/api/v1/predict/titer', () =>
        HttpResponse.json(
          { success: false, error: 'Model not available' } satisfies ApiResponse,
          { status: 500 },
        ),
      ),
    );

    const user = userEvent.setup();
    renderPredictions('PRED-ERR');

    await waitFor(() => {
      expect(screen.getByText(/predictions — PRED-ERR/i)).toBeInTheDocument();
    });

    const predictBtn = await screen.findByRole('button', { name: /predict/i });
    await user.click(predictBtn);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
  });
});
