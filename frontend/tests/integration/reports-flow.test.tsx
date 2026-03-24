/**
 * Integration tests for the Reports page.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * component → hook → API client (Axios) → MSW mock server.
 *
 * Validates: Requirements 15.1-15.11, 24.5
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeAll, afterAll, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/server';
import { AuthContext, type AuthContextValue } from '@/core/auth/AuthContext';
import type { ApiResponse, ReportSummary, PaginationMeta } from '@/types';
import { makeReport, makeReportDetail } from '@/mocks/data';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
}

const analystAuth: AuthContextValue = {
  user: { username: 'analyst1', roles: ['analyst'], email: 'a@example.com' },
  isAuthenticated: true,
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
};

const approverAuth: AuthContextValue = {
  ...analystAuth,
  user: { username: 'approver1', roles: ['approver'], email: 'ap@example.com' },
};

// Import after vi.mock calls would go here but we have none to mock for Reports
import ReportsPage from '@/modules/module1/pages/Reports';

function renderReports(auth: AuthContextValue = analystAuth) {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <ReportsPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe('Reports page — MSW integration', () => {
  it('loads and displays reports from the API', async () => {
    const reports: ReportSummary[] = [
      makeReport({ id: 'RPT-INT-001', title: 'Batch Report — B001', status: 'completed' }),
      makeReport({ id: 'RPT-INT-002', title: 'Weekly Trend', status: 'signed', report_type: 'weekly_trend' }),
    ];

    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: reports,
          meta: { total: 2, page: 1, limit: 25 } satisfies PaginationMeta,
        } satisfies ApiResponse),
      ),
    );

    renderReports();

    await waitFor(() => {
      expect(screen.getByText('RPT-INT-001')).toBeInTheDocument();
    });
    expect(screen.getByText('RPT-INT-002')).toBeInTheDocument();
  });

  it('displays error when report list API fails', async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json(
          { success: false, error: 'Service unavailable' } satisfies ApiResponse,
          { status: 503 },
        ),
      ),
    );

    renderReports();

    await waitFor(() => {
      expect(screen.getByText(/failed to load reports/i)).toBeInTheDocument();
    });
  });

  it('generates a report via the dialog and API', { timeout: 15_000 }, async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: [],
          meta: { total: 0, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
      http.post('*/api/v1/reports/generate', async ({ request }) => {
        const body = (await request.json()) as { batch_id: string; report_type: string };
        return HttpResponse.json({
          success: true,
          data: makeReportDetail({
            id: 'RPT-GEN',
            batch_id: body.batch_id,
            status: 'pending',
          }),
        } satisfies ApiResponse);
      }),
    );

    const user = userEvent.setup();
    renderReports();

    // Wait for page to load
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /generate report/i })).toBeInTheDocument();
    });

    // Open generate dialog
    await user.click(screen.getByRole('button', { name: /generate report/i }));

    // Fill in batch ID
    const batchInput = screen.getByPlaceholderText(/e\.g\. BATCH-001/i);
    await user.type(batchInput, 'BATCH-GEN-001');

    // Submit
    const generateBtn = screen.getAllByRole('button', { name: /generate$/i }).find(
      (btn) => btn.closest('[role="dialog"]'),
    );
    expect(generateBtn).toBeDefined();
    await user.click(generateBtn!);

    // Dialog should close (mutation succeeded)
    await waitFor(() => {
      expect(screen.queryByPlaceholderText(/e\.g\. BATCH-001/i)).not.toBeInTheDocument();
    });
  });

  it('shows report generation error in dialog', { timeout: 15_000 }, async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: [],
          meta: { total: 0, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
      http.post('*/api/v1/reports/generate', () =>
        HttpResponse.json(
          { success: false, error: 'Batch not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    const user = userEvent.setup();
    renderReports();

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /generate report/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /generate report/i }));
    await user.type(screen.getByPlaceholderText(/e\.g\. BATCH-001/i), 'MISSING');

    const generateBtn = screen.getAllByRole('button', { name: /generate$/i }).find(
      (btn) => btn.closest('[role="dialog"]'),
    );
    await user.click(generateBtn!);

    // Error should appear in dialog
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
  });

  it('shows Sign button for approver on completed reports', async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: [makeReport({ id: 'RPT-SIGN', status: 'completed' })],
          meta: { total: 1, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
    );

    renderReports(approverAuth);

    await waitFor(() => {
      expect(screen.getByText('RPT-SIGN')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /sign/i })).toBeInTheDocument();
  });

  it('hides Sign button for analyst role', async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: [makeReport({ id: 'RPT-NOSIGN', status: 'completed' })],
          meta: { total: 1, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
    );

    renderReports(analystAuth);

    await waitFor(() => {
      expect(screen.getByText('RPT-NOSIGN')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /^sign$/i })).not.toBeInTheDocument();
  });

  it('shows PDF download button for completed reports', async () => {
    server.use(
      http.get('*/api/v1/reports', () =>
        HttpResponse.json({
          success: true,
          data: [makeReport({ id: 'RPT-DL', status: 'completed' })],
          meta: { total: 1, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
    );

    renderReports();

    await waitFor(() => {
      expect(screen.getByText('RPT-DL')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /pdf/i })).toBeInTheDocument();
  });
});
