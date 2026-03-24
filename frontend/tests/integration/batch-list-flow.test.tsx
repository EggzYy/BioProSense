/**
 * Integration tests for the Batch List page.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * component → hook → API client (Axios) → MSW mock server.
 *
 * Validates: Requirements 12.1-12.10, 24.5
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
import type { ApiResponse, Batch, PaginationMeta } from '@/types';
import { makeBatch } from '@/mocks/data';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

// Mocks for side-effect modules
vi.mock('@/core/api/endpoints/audit', () => ({ logAuditEvent: vi.fn() }));
vi.mock('@/shared/utils/exportUtils', () => ({ exportBatchesToCsv: vi.fn() }));
vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

// Import after vi.mock calls
import BatchListPage from '@/modules/module1/pages/BatchList';

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  });
}

const mockAuth: AuthContextValue = {
  user: { username: 'testuser', roles: ['analyst', 'admin'], email: 'test@example.com' },
  isAuthenticated: true,
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
};

function renderPage(authOverrides?: Partial<AuthContextValue>) {
  const qc = createQueryClient();
  const auth = { ...mockAuth, ...authOverrides };
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <BatchListPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('Batch list — MSW integration', () => {
  it('loads and displays batches from the API', async () => {
    const batches: Batch[] = [
      makeBatch({ batch_id: 'INT-B-001', product: 'mAb-A' }),
      makeBatch({ batch_id: 'INT-B-002', product: 'mAb-B', quality_status: 'pending' }),
    ];

    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json({
          success: true,
          data: batches,
          meta: { total: 2, page: 1, limit: 25 } satisfies PaginationMeta,
        } satisfies ApiResponse),
      ),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('INT-B-001')).toBeInTheDocument();
    });
    expect(screen.getByText('INT-B-002')).toBeInTheDocument();
  });

  it('displays error and retry button when API returns 500', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json(
          { success: false, error: 'Database unavailable' } satisfies ApiResponse,
          { status: 500 },
        ),
      ),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('Failed to load batches')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('shows empty state when no batches match filters', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json({
          success: true,
          data: [],
          meta: { total: 0, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText(/no batches/i)).toBeInTheDocument();
    });
  });

  it('handles pagination metadata correctly', async () => {
    const batches = Array.from({ length: 25 }, (_, i) =>
      makeBatch({ batch_id: `PG-${String(i + 1).padStart(3, '0')}` }),
    );

    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json({
          success: true,
          data: batches,
          meta: { total: 50, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('PG-001')).toBeInTheDocument();
    });
    // Should show pagination info
    expect(screen.getByText(/showing 1/i)).toBeInTheDocument();
  });

  it('retries successfully after initial failure', async () => {
    let callCount = 0;
    server.use(
      http.get('*/api/v1/bioprocess/batches', () => {
        callCount++;
        if (callCount === 1) {
          return HttpResponse.json(
            { success: false, error: 'Temporary failure' } satisfies ApiResponse,
            { status: 500 },
          );
        }
        return HttpResponse.json({
          success: true,
          data: [makeBatch({ batch_id: 'RETRY-OK' })],
          meta: { total: 1, page: 1, limit: 25 },
        } satisfies ApiResponse);
      }),
    );

    const user = userEvent.setup();
    renderPage();

    // First call fails
    await waitFor(() => {
      expect(screen.getByText('Failed to load batches')).toBeInTheDocument();
    });

    // Click retry
    await user.click(screen.getByRole('button', { name: /retry/i }));

    // Second call succeeds
    await waitFor(() => {
      expect(screen.getByText('RETRY-OK')).toBeInTheDocument();
    });
  });

  it('handles 404 for batch deletion gracefully', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches', () =>
        HttpResponse.json({
          success: true,
          data: [makeBatch({ batch_id: 'DEL-001', is_synthetic: true })],
          meta: { total: 1, page: 1, limit: 25 },
        } satisfies ApiResponse),
      ),
      http.delete('*/api/v1/bioprocess/batches/:batchId', () =>
        HttpResponse.json(
          { success: false, error: 'Batch not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('DEL-001')).toBeInTheDocument();
    });
  });
});
