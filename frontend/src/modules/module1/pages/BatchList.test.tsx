import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { Batch } from '@/types';
import { useBatchStore } from '../stores/batchStore';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockRefetch = vi.fn();
let mockUseBatchesReturn: {
  data: { batches: Batch[]; meta: { total: number; page: number; limit: number } } | undefined;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => void;
} = {
  data: undefined,
  isLoading: true,
  isError: false,
  error: null,
  refetch: mockRefetch,
};

vi.mock('../hooks/useBatches', () => ({
  useBatches: () => mockUseBatchesReturn,
  useDeleteBatch: () => ({
    mutate: vi.fn(),
    isPending: false,
    isError: false,
    error: null,
    reset: vi.fn(),
  }),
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
    canDeleteSyntheticData: true,
  }),
}));

vi.mock('@/core/api/endpoints/audit', () => ({
  logAuditEvent: vi.fn(),
}));

vi.mock('@/shared/utils/exportUtils', () => ({
  exportBatchesToCsv: vi.fn(),
}));

vi.mock('@/shared/components/PrintButton', () => ({
  PrintButton: () => <button>Print</button>,
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function makeBatch(overrides: Partial<Batch> = {}): Batch {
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
    created_at: '2024-06-01T00:00:00Z',
    ...overrides,
  };
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
}

function renderBatchList() {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <BatchListLazy />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// We import the default export directly (not lazy) for tests
import BatchListLazy from './BatchList';

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('BatchList', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useBatchStore.getState().resetFilters();
    useBatchStore.getState().setSort('start_date', 'desc');
    mockUseBatchesReturn = {
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };
  });

  it('shows loading spinner while data is loading', () => {
    renderBatchList();
    expect(screen.getByText('Loading batches…')).toBeInTheDocument();
  });

  it('shows error alert with retry button on error', async () => {
    mockUseBatchesReturn = {
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error('Network failure'),
      refetch: mockRefetch,
    };

    renderBatchList();

    expect(screen.getByText('Failed to load batches')).toBeInTheDocument();
    expect(screen.getByText('Network failure')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(mockRefetch).toHaveBeenCalled();
  });

  it('renders batch table with correct columns and data', () => {
    const batches = [
      makeBatch({ batch_id: 'BATCH-001', product: 'mAb-A', final_titer_g_l: 4.25 }),
      makeBatch({ batch_id: 'BATCH-002', product: 'mAb-B', final_titer_g_l: 3.10, quality_status: 'pending' }),
    ];

    mockUseBatchesReturn = {
      data: { batches, meta: { total: 2, page: 1, limit: 25 } },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();

    // Column headers — use getAllByText for "Product" since BatchFilters also renders it
    expect(screen.getByText('Batch ID')).toBeInTheDocument();
    expect(screen.getAllByText('Product').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Start Date').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Status')).toBeInTheDocument();
    expect(screen.getByText('Final Titer')).toBeInTheDocument();

    // Row data
    expect(screen.getByText('BATCH-001')).toBeInTheDocument();
    expect(screen.getByText('BATCH-002')).toBeInTheDocument();
    expect(screen.getByText('4.25 g/L')).toBeInTheDocument();
    expect(screen.getByText('3.10 g/L')).toBeInTheDocument();
    expect(screen.getByText('Released')).toBeInTheDocument();
    expect(screen.getByText('Pending')).toBeInTheDocument();
  });

  it('displays page range text', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [makeBatch()],
        meta: { total: 150, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    expect(screen.getByText(/Showing 1.25 of 150 batches/)).toBeInTheDocument();
  });

  it('displays "No batches found" when total is 0', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [],
        meta: { total: 0, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    expect(screen.getByText('No batches found')).toBeInTheDocument();
  });

  it('navigates to batch detail on row click', async () => {
    mockUseBatchesReturn = {
      data: {
        batches: [makeBatch({ batch_id: 'BATCH-042' })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    await userEvent.click(screen.getByText('BATCH-042'));
    expect(mockNavigate).toHaveBeenCalledWith('/bioprocess/batches/BATCH-042');
  });

  it('shows synthetic badge for synthetic batches', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [makeBatch({ batch_id: 'SYN-001', is_synthetic: true })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    expect(screen.getByText('Synthetic')).toBeInTheDocument();
  });

  it('does not show synthetic badge for non-synthetic batches', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [makeBatch({ is_synthetic: false })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    expect(screen.queryByText('Synthetic')).not.toBeInTheDocument();
  });

  it('renders BatchFilters component', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [],
        meta: { total: 0, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    // BatchFilters renders a "Reset Filters" button
    expect(screen.getByRole('button', { name: /reset filters/i })).toBeInTheDocument();
  });

  it('formats null titer as dash', () => {
    mockUseBatchesReturn = {
      data: {
        batches: [makeBatch({ final_titer_g_l: null })],
        meta: { total: 1, page: 1, limit: 25 },
      },
      isLoading: false,
      isError: false,
      error: null,
      refetch: mockRefetch,
    };

    renderBatchList();
    // formatTiter returns '—' for null
    expect(screen.getByText('—')).toBeInTheDocument();
  });

  /* ------------------------------------------------------------------ */
  /*  Batch Selection for Comparison                                     */
  /* ------------------------------------------------------------------ */

  describe('batch selection', () => {
    const twoBatches = [
      makeBatch({ batch_id: 'BATCH-001' }),
      makeBatch({ batch_id: 'BATCH-002' }),
    ];

    function renderWithBatches(batches = twoBatches) {
      mockUseBatchesReturn = {
        data: { batches, meta: { total: batches.length, page: 1, limit: 25 } },
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetch,
      };
      return renderBatchList();
    }

    beforeEach(() => {
      useBatchStore.getState().clearSelection();
    });

    it('renders a checkbox for each batch row', () => {
      renderWithBatches();
      expect(screen.getByRole('checkbox', { name: /select batch-001/i })).toBeInTheDocument();
      expect(screen.getByRole('checkbox', { name: /select batch-002/i })).toBeInTheDocument();
    });

    it('clicking checkbox toggles selection in store', async () => {
      renderWithBatches();
      const cb = screen.getByRole('checkbox', { name: /select batch-001/i });

      await userEvent.click(cb);
      expect(useBatchStore.getState().selectedBatchIds).toContain('BATCH-001');

      await userEvent.click(cb);
      expect(useBatchStore.getState().selectedBatchIds).not.toContain('BATCH-001');
    });

    it('shows "Compare Batches" button when 2-5 batches selected', async () => {
      renderWithBatches();

      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-001/i }));
      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-002/i }));

      const btn = screen.getByRole('button', { name: /compare batches/i });
      expect(btn).toBeInTheDocument();
      expect(btn).toBeEnabled();
    });

    it('disables "Compare Batches" button when only 1 batch selected', async () => {
      renderWithBatches();

      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-001/i }));

      const btn = screen.getByRole('button', { name: /compare batches/i });
      expect(btn).toBeDisabled();
    });

    it('"Clear Selection" button clears all selections', async () => {
      renderWithBatches();

      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-001/i }));
      expect(screen.getByText(/1 batch selected/i)).toBeInTheDocument();

      await userEvent.click(screen.getByRole('button', { name: /clear selection/i }));
      expect(useBatchStore.getState().selectedBatchIds).toHaveLength(0);
      expect(screen.queryByText(/batch(es)? selected/i)).not.toBeInTheDocument();
    });

    it('checkbox click does not trigger row navigation', async () => {
      renderWithBatches();

      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-001/i }));
      expect(mockNavigate).not.toHaveBeenCalled();
    });

    it('navigates to comparison page with selected batch IDs', async () => {
      renderWithBatches();

      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-001/i }));
      await userEvent.click(screen.getByRole('checkbox', { name: /select batch-002/i }));

      await userEvent.click(screen.getByRole('button', { name: /compare batches/i }));
      expect(mockNavigate).toHaveBeenCalledWith(
        '/bioprocess/comparison?batches=BATCH-001,BATCH-002',
      );
    });
  });
});
