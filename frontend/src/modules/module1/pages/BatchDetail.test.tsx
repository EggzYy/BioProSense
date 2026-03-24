import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { BatchDetailResponse, ProcessDataPoint } from '@/types';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

let mockBatchReturn: {
  data: BatchDetailResponse | undefined;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => void;
};

let mockProcessDataReturn: {
  data: ProcessDataPoint[] | undefined;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => void;
};

const mockRefetchBatch = vi.fn();
const mockRefetchPD = vi.fn();

vi.mock('../hooks/useBatches', () => ({
  useBatch: () => mockBatchReturn,
  useProcessData: () => mockProcessDataReturn,
}));

vi.mock('@/core/auth/useAuth', () => ({
  useAuth: () => ({
    user: { username: 'testuser', roles: ['analyst'] },
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshToken: vi.fn(),
  }),
}));

vi.mock('@/shared/hooks/usePermissions', () => ({
  usePermissions: () => ({
    canExportData: true,
    canGenerateReports: true,
    canSignReports: false,
    canRequestPredictions: true,
    canGenerateSyntheticData: true,
    canDeleteSyntheticData: false,
  }),
}));

vi.mock('@/core/api/endpoints/audit', () => ({
  logAuditEvent: vi.fn(),
}));

// Mock ParameterChart to avoid Recharts rendering issues in jsdom
vi.mock('../components/ParameterChart', () => ({
  ParameterChart: ({ title }: { title: string }) => (
    <div data-testid={`chart-${title}`}>{title}</div>
  ),
}));

// Mock PrintButton
vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function makeBatchDetail(overrides: Partial<BatchDetailResponse> = {}): BatchDetailResponse {
  return {
    batch_id: 'BATCH-001',
    product: 'mAb-A',
    facility: 'Plant-A',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2024-06-01T00:00:00Z',
    end_date: '2024-06-15T00:00:00Z',
    final_titer_g_l: 4.25,
    final_viability_pct: 85.0,
    quality_status: 'released',
    parameter_stats: {
      VCD: { mean: 10, std: 2, min: 0.5, max: 18 },
    },
    ...overrides,
  };
}

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderBatchDetail(batchId = 'BATCH-001') {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/bioprocess/batches/${batchId}`]}>
        <Routes>
          <Route path="/bioprocess/batches/:batchId" element={<BatchDetailLazy />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

import BatchDetailLazy from './BatchDetail';

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('BatchDetail', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockBatchReturn = {
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = {
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: mockRefetchPD,
    };
  });

  it('shows loading spinner while data is loading', () => {
    renderBatchDetail();
    expect(screen.getByText('Loading batch details…')).toBeInTheDocument();
  });

  it('shows error alert when batch fetch fails', () => {
    mockBatchReturn = {
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error('Not found'),
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = {
      data: undefined,
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchPD,
    };
    renderBatchDetail();
    expect(screen.getByText('Failed to load batch')).toBeInTheDocument();
    expect(screen.getByText('Not found')).toBeInTheDocument();
  });

  it('shows "Batch not found" when batch is undefined after loading', () => {
    mockBatchReturn = {
      data: undefined,
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = {
      data: undefined,
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchPD,
    };
    renderBatchDetail();
    expect(screen.getByText('Batch not found')).toBeInTheDocument();
  });

  it('renders batch summary cards with correct data', () => {
    mockBatchReturn = {
      data: makeBatchDetail(),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = {
      data: [],
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchPD,
    };
    renderBatchDetail();

    expect(screen.getByText('BATCH-001')).toBeInTheDocument();
    expect(screen.getByText('mAb-A')).toBeInTheDocument();
    expect(screen.getByText('Plant-A')).toBeInTheDocument();
    expect(screen.getByText('4.25 g/L')).toBeInTheDocument();
    expect(screen.getByText('85.0%')).toBeInTheDocument();
    // "released" appears in both the status chip and the Quality summary card
    expect(screen.getAllByText('released').length).toBeGreaterThanOrEqual(2);
  });

  it('shows quality status chip', () => {
    mockBatchReturn = {
      data: makeBatchDetail({ quality_status: 'released' }),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.getAllByText('released').length).toBeGreaterThanOrEqual(1);
  });

  it('shows Synthetic badge for synthetic batches', () => {
    mockBatchReturn = {
      data: makeBatchDetail({ is_synthetic: true }),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.getByText('Synthetic')).toBeInTheDocument();
  });

  it('shows Predict Titer button for in-progress batches', () => {
    mockBatchReturn = {
      data: makeBatchDetail({ quality_status: 'pending', end_date: null }),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.getByRole('button', { name: /predict titer/i })).toBeInTheDocument();
  });

  it('does not show Predict Titer button for completed batches', () => {
    mockBatchReturn = {
      data: makeBatchDetail({ quality_status: 'released', end_date: '2024-06-15T00:00:00Z' }),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.queryByRole('button', { name: /predict titer/i })).not.toBeInTheDocument();
  });

  it('navigates back to batch list on back button click', async () => {
    mockBatchReturn = {
      data: makeBatchDetail(),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    await userEvent.click(screen.getByRole('button', { name: /batches/i }));
    expect(mockNavigate).toHaveBeenCalledWith('/bioprocess/batches');
  });

  it('renders parameter charts when process data is available', () => {
    const pd: ProcessDataPoint[] = [
      { time: '2024-06-01T00:00:00Z', batch_id: 'BATCH-001', parameter_name: 'pH', parameter_value: 7.0, unit: '' },
    ];
    mockBatchReturn = {
      data: makeBatchDetail(),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: pd, isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.getByText('Process Parameters')).toBeInTheDocument();
    expect(screen.getByTestId('chart-Cell Growth')).toBeInTheDocument();
  });

  it('shows message when no process data available', () => {
    mockBatchReturn = {
      data: makeBatchDetail(),
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockProcessDataReturn = { data: [], isLoading: false, isError: false, error: null, refetch: mockRefetchPD };
    renderBatchDetail();
    expect(screen.getByText('No process data available for this batch.')).toBeInTheDocument();
  });
});
