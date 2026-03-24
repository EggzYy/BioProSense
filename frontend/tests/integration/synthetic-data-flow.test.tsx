/**
 * Frontend integration tests for synthetic data generation flow.
 *
 * Uses MSW v2 to intercept real API calls made by the actual hooks/client,
 * testing the full component → hook → API client → MSW mock server pipeline.
 *
 * **Validates: Requirements 24.5**
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeAll, afterAll, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { AuthContext, type AuthContextValue } from '@/core/auth/AuthContext';
import type { ApiResponse, Batch, BatchGenerationResponse, BulkGenerationResponse, PaginationMeta } from '@/types';

// ---------------------------------------------------------------------------
// MSW server setup
// ---------------------------------------------------------------------------

const server = setupServer();

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

// ---------------------------------------------------------------------------
// Mocks for modules that make side-effect API calls or use browser APIs
// ---------------------------------------------------------------------------

vi.mock('@/core/api/endpoints/audit', () => ({
  logAuditEvent: vi.fn(),
}));

vi.mock('@/shared/utils/exportUtils', () => ({
  exportBatchesToCsv: vi.fn(),
}));

vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

// ---------------------------------------------------------------------------
// Test helpers
// ---------------------------------------------------------------------------

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });
}

const mockAuthValue: AuthContextValue = {
  user: { username: 'testuser', roles: ['analyst', 'admin'], email: 'test@example.com' },
  isAuthenticated: true,
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
};

function renderWithProviders(ui: React.ReactElement, authOverrides?: Partial<AuthContextValue>) {
  const qc = createQueryClient();
  const authValue = { ...mockAuthValue, ...authOverrides };
  return {
    ...render(
      <QueryClientProvider client={qc}>
        <AuthContext.Provider value={authValue}>
          <MemoryRouter>{ui}</MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>,
    ),
    queryClient: qc,
  };
}


// ---------------------------------------------------------------------------
// Lazy imports — must come after vi.mock calls
// ---------------------------------------------------------------------------

import SyntheticDataPage from '@/modules/module1/pages/SyntheticData';
import BatchListPage from '@/modules/module1/pages/BatchList';

// ---------------------------------------------------------------------------
// 1. Synthetic batch generation flow (single)
// ---------------------------------------------------------------------------

describe('Synthetic batch generation flow', () => {
  it('submits form and displays success with batch_id from API', async () => {
    const batchResponse: BatchGenerationResponse = {
      batch_id: 'SYN-INT-001',
      seed_used: 42,
      generation_time_seconds: 2.3,
      record_count: 1200,
      scenario: 'normal',
    };

    server.use(
      http.post('*/api/v1/synthetic/batches', () => {
        return HttpResponse.json({
          success: true,
          data: batchResponse,
        } satisfies ApiResponse<BatchGenerationResponse>);
      }),
    );

    const user = userEvent.setup();
    renderWithProviders(<SyntheticDataPage />);

    // The form renders with default values — just click Generate
    const submitBtn = screen.getByRole('button', { name: /generate batch/i });
    await user.click(submitBtn);

    // Wait for success message
    await waitFor(() => {
      expect(screen.getByText(/batch generated successfully/i)).toBeInTheDocument();
    });

    expect(screen.getByText('SYN-INT-001')).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 2. Bulk generation flow
// ---------------------------------------------------------------------------

describe('Bulk generation flow', () => {
  it('submits bulk form and displays multiple batch results', async () => {
    const bulkResponse: BulkGenerationResponse = {
      batches: [
        { batch_id: 'SYN-BULK-001', seed_used: 1, generation_time_seconds: 1.1, record_count: 800, scenario: 'normal' },
        { batch_id: 'SYN-BULK-002', seed_used: 2, generation_time_seconds: 1.2, record_count: 810, scenario: 'normal' },
        { batch_id: 'SYN-BULK-003', seed_used: 3, generation_time_seconds: 1.0, record_count: 790, scenario: 'normal' },
      ],
      total_generation_time_seconds: 3.3,
    };

    server.use(
      http.post('*/api/v1/synthetic/batches/bulk', () => {
        return HttpResponse.json({
          success: true,
          data: bulkResponse,
        } satisfies ApiResponse<BulkGenerationResponse>);
      }),
    );

    const user = userEvent.setup();
    renderWithProviders(<SyntheticDataPage />);

    // Change batch count to 3
    const countInput = screen.getByLabelText(/number of batches/i);
    await user.clear(countInput);
    await user.type(countInput, '3');

    // Submit — button text changes for bulk
    const submitBtn = screen.getByRole('button', { name: /generate 3 batches/i });
    await user.click(submitBtn);

    await waitFor(() => {
      expect(screen.getByText(/3 batches generated successfully/i)).toBeInTheDocument();
    });

    expect(screen.getByText('SYN-BULK-001')).toBeInTheDocument();
    expect(screen.getByText('SYN-BULK-002')).toBeInTheDocument();
    expect(screen.getByText('SYN-BULK-003')).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 3. Batch list loading with API
// ---------------------------------------------------------------------------

describe('Batch list loading with API', () => {
  it('renders batches from the API in the table', async () => {
    const batches: Batch[] = [
      {
        batch_id: 'BATCH-API-001',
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
      },
      {
        batch_id: 'BATCH-API-002',
        product: 'mAb-B',
        facility: 'FAC-002',
        bioreactor_id: 'BR-02',
        scale_liters: 5000,
        start_date: '2024-07-01T00:00:00Z',
        end_date: '2024-07-15T00:00:00Z',
        final_titer_g_l: 3.2,
        final_viability_pct: 85,
        quality_status: 'pending',
        created_at: '2024-07-01T00:00:00Z',
      },
    ];

    server.use(
      http.get('*/api/v1/bioprocess/batches', () => {
        return HttpResponse.json({
          success: true,
          data: batches,
          meta: { total: 2, page: 1, limit: 25 } satisfies PaginationMeta,
        } satisfies ApiResponse<Batch[]>);
      }),
    );

    renderWithProviders(<BatchListPage />);

    await waitFor(() => {
      expect(screen.getByText('BATCH-API-001')).toBeInTheDocument();
    });

    expect(screen.getByText('BATCH-API-002')).toBeInTheDocument();
    expect(screen.getByText(/showing 1/i)).toBeInTheDocument();
  });
});


// ---------------------------------------------------------------------------
// 4. Error handling — server error (500)
// ---------------------------------------------------------------------------

describe('Error handling — server error', () => {
  it('displays error message with retry when API returns 500', async () => {
    server.use(
      http.post('*/api/v1/synthetic/batches', () => {
        return HttpResponse.json(
          { success: false, error: 'Internal server error' } satisfies ApiResponse,
          { status: 500 },
        );
      }),
    );

    const user = userEvent.setup();
    renderWithProviders(<SyntheticDataPage />);

    await user.click(screen.getByRole('button', { name: /generate batch/i }));

    await waitFor(() => {
      expect(screen.getByText('Generation failed')).toBeInTheDocument();
    });

    // Retry button should be present
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 5. Error handling — validation error (422)
// ---------------------------------------------------------------------------

describe('Error handling — validation error', () => {
  it('displays validation error when API returns 422', async () => {
    server.use(
      http.post('*/api/v1/synthetic/batches', () => {
        return HttpResponse.json(
          {
            success: false,
            error: 'Validation failed',
            detail: [
              { loc: ['body', 'scale_liters'], msg: 'Value must be greater than 0', type: 'value_error' },
            ],
          },
          { status: 422 },
        );
      }),
    );

    const user = userEvent.setup();
    renderWithProviders(<SyntheticDataPage />);

    await user.click(screen.getByRole('button', { name: /generate batch/i }));

    await waitFor(() => {
      expect(screen.getByText('Generation failed')).toBeInTheDocument();
    });
  });
});

// ---------------------------------------------------------------------------
// 6. Batch list error handling
// ---------------------------------------------------------------------------

describe('Batch list error handling', () => {
  it('displays error when batch list API fails', async () => {
    server.use(
      http.get('*/api/v1/bioprocess/batches', () => {
        return HttpResponse.json(
          { success: false, error: 'Database unavailable' } satisfies ApiResponse,
          { status: 500 },
        );
      }),
    );

    renderWithProviders(<BatchListPage />);

    await waitFor(() => {
      expect(screen.getByText('Failed to load batches')).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });
});
