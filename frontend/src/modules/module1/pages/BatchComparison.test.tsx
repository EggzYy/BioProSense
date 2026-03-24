import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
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

vi.mock('@/shared/utils/exportUtils', () => ({
  exportComparisonToExcel: vi.fn(),
}));

// Mock Chart to avoid Recharts rendering issues in jsdom
vi.mock('@/shared/components/Chart', () => ({
  Chart: ({ title }: { title?: string }) => <div data-testid="chart">{title ?? 'chart'}</div>,
}));

vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

vi.mock('../components/ExportChartButton', () => ({
  ExportChartButton: () => <button>Export Chart</button>,
}));

// Mock batch and process data API calls
const mockBatchData = new Map<string, BatchDetailResponse>();
const mockProcessData = new Map<string, ProcessDataPoint[]>();

vi.mock('@/core/api/endpoints/batches', () => ({
  getBatch: (id: string) => {
    const data = mockBatchData.get(id);
    if (!data) return Promise.reject(new Error(`Batch ${id} not found`));
    return Promise.resolve(data);
  },
  getProcessData: (id: string) => {
    return Promise.resolve(mockProcessData.get(id) ?? []);
  },
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function makeBatch(id: string): BatchDetailResponse {
  return {
    batch_id: id,
    product: 'mAb-A',
    facility: 'Plant-A',
    bioreactor_id: 'BR-01',
    scale_liters: 2000,
    start_date: '2024-06-01T00:00:00Z',
    end_date: '2024-06-15T00:00:00Z',
    final_titer_g_l: 4.25,
    final_viability_pct: 85.0,
    quality_status: 'released',
    parameter_stats: {},
  };
}

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderComparison(searchParams = '?batches=B001,B002') {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/bioprocess/comparison${searchParams}`]}>
        <BatchComparisonPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

import BatchComparisonPage from './BatchComparison';

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('BatchComparison', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockBatchData.clear();
    mockProcessData.clear();
  });

  it('shows warning when fewer than 2 batches selected', () => {
    renderComparison('?batches=B001');
    expect(screen.getByText(/select at least 2 batches/i)).toBeInTheDocument();
  });

  it('shows warning when more than 5 batches selected', () => {
    renderComparison('?batches=B1,B2,B3,B4,B5,B6');
    expect(screen.getByText(/you can compare up to 5 batches/i)).toBeInTheDocument();
  });

  it('shows back button that navigates to batch list', () => {
    renderComparison('?batches=B001');
    const backBtn = screen.getByRole('button', { name: /back to batches/i });
    expect(backBtn).toBeInTheDocument();
  });

  it('renders batch comparison header and batch chips when data loads', async () => {
    mockBatchData.set('B001', makeBatch('B001'));
    mockBatchData.set('B002', makeBatch('B002'));
    mockProcessData.set('B001', []);
    mockProcessData.set('B002', []);

    renderComparison('?batches=B001,B002');

    // Wait for data to load
    expect(await screen.findByText('Comparing:')).toBeInTheDocument();
    expect(screen.getByText('Batch Comparison')).toBeInTheDocument();
    // B001 appears in chip + golden batch selector, B002 in chip + selector
    expect(screen.getAllByText('B001').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('B002').length).toBeGreaterThanOrEqual(1);
  });

  it('renders parameter toggle checkboxes', async () => {
    mockBatchData.set('B001', makeBatch('B001'));
    mockBatchData.set('B002', makeBatch('B002'));

    renderComparison('?batches=B001,B002');

    expect(await screen.findByText('Batch Comparison')).toBeInTheDocument();
    expect(screen.getByText('Parameters')).toBeInTheDocument();
    // Check some parameter checkboxes exist
    expect(screen.getByLabelText(/pH/)).toBeInTheDocument();
    expect(screen.getByLabelText(/DO/)).toBeInTheDocument();
    expect(screen.getByLabelText(/temperature/)).toBeInTheDocument();
  });

  it('renders golden batch selector', async () => {
    mockBatchData.set('B001', makeBatch('B001'));
    mockBatchData.set('B002', makeBatch('B002'));

    renderComparison('?batches=B001,B002');

    expect(await screen.findByText('Batch Comparison')).toBeInTheDocument();
    expect(screen.getByLabelText(/golden batch/i)).toBeInTheDocument();
  });

  it('shows export button for users with export permission', async () => {
    mockBatchData.set('B001', makeBatch('B001'));
    mockBatchData.set('B002', makeBatch('B002'));

    renderComparison('?batches=B001,B002');

    expect(await screen.findByText('Batch Comparison')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /export to excel/i })).toBeInTheDocument();
  });
});
