import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { BatchDetailResponse, Batch } from '@/types';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockNavigate = vi.fn();
const mockSetSearchParams = vi.fn();
let mockSearchParams = new URLSearchParams();

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return {
    ...actual,
    useNavigate: () => mockNavigate,
    useSearchParams: () => [mockSearchParams, mockSetSearchParams],
  };
});

const mockRefetchBatch = vi.fn();
let mockUseBatchReturn: {
  data: BatchDetailResponse | undefined;
  isLoading: boolean;
  isError: boolean;
  error: Error | null;
  refetch: () => void;
} = {
  data: undefined,
  isLoading: true,
  isError: false,
  error: null,
  refetch: mockRefetchBatch,
};

let mockUseBatchesReturn: {
  data: { batches: Batch[]; meta: { total: number; page: number; limit: number } } | undefined;
  isLoading: boolean;
} = {
  data: undefined,
  isLoading: false,
};

vi.mock('../hooks/useBatches', () => ({
  useBatch: () => mockUseBatchReturn,
  useBatches: () => mockUseBatchesReturn,
}));

vi.mock('../components/PredictionForm', () => ({
  PredictionForm: ({ batchId, predictionType }: { batchId: string; predictionType: string }) => (
    <div data-testid="prediction-form">
      PredictionForm: {batchId} / {predictionType}
    </div>
  ),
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
    end_date: null,
    final_titer_g_l: null,
    final_viability_pct: 85.0,
    quality_status: 'pending',
    parameter_stats: {},
    ...overrides,
  };
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
}

function renderPredictions() {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <PredictionsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

import PredictionsPage from './Predictions';

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('Predictions', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSearchParams = new URLSearchParams();
    mockUseBatchReturn = {
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: mockRefetchBatch,
    };
    mockUseBatchesReturn = {
      data: undefined,
      isLoading: false,
    };
  });

  describe('no batch selected', () => {
    it('shows batch selector when no batch query param', () => {
      renderPredictions();
      expect(screen.getByText('Select a Batch')).toBeInTheDocument();
      expect(screen.getByText('Predictions')).toBeInTheDocument();
    });

    it('renders autocomplete for batch selection', () => {
      mockUseBatchesReturn = {
        data: {
          batches: [
            {
              batch_id: 'BATCH-001',
              product: 'mAb-A',
              facility: 'Plant-A',
              bioreactor_id: 'BR-01',
              scale_liters: 2000,
              start_date: '2024-06-01T00:00:00Z',
              end_date: null,
              final_titer_g_l: null,
              final_viability_pct: null,
              quality_status: 'pending',
              created_at: '2024-06-01T00:00:00Z',
            },
          ],
          meta: { total: 1, page: 1, limit: 100 },
        },
        isLoading: false,
      };

      renderPredictions();
      expect(screen.getByLabelText('Batch')).toBeInTheDocument();
    });
  });

  describe('with batch selected', () => {
    beforeEach(() => {
      mockSearchParams = new URLSearchParams('batch=BATCH-001');
    });

    it('shows loading spinner while batch is loading', () => {
      renderPredictions();
      expect(screen.getByText('Loading batch details…')).toBeInTheDocument();
    });

    it('shows error alert on batch fetch error', async () => {
      mockUseBatchReturn = {
        data: undefined,
        isLoading: false,
        isError: true,
        error: new Error('Network failure'),
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByText('Failed to load batch')).toBeInTheDocument();
      expect(screen.getByText('Network failure')).toBeInTheDocument();

      await userEvent.click(screen.getByRole('button', { name: /retry/i }));
      expect(mockRefetchBatch).toHaveBeenCalled();
    });

    it('shows batch not found when batch data is null after loading', () => {
      mockUseBatchReturn = {
        data: undefined,
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByText('Batch not found')).toBeInTheDocument();
      expect(screen.getByText(/No batch found with ID "BATCH-001"/)).toBeInTheDocument();
    });

    it('renders batch header with batch_id, product, and status', () => {
      mockUseBatchReturn = {
        data: makeBatchDetail(),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByText('Predictions — BATCH-001')).toBeInTheDocument();
      expect(screen.getByText('mAb-A')).toBeInTheDocument();
      expect(screen.getByText('pending')).toBeInTheDocument();
    });

    it('renders all four prediction type tabs', () => {
      mockUseBatchReturn = {
        data: makeBatchDetail(),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByRole('tab', { name: 'Titer' })).toBeInTheDocument();
      expect(screen.getByRole('tab', { name: 'Viability' })).toBeInTheDocument();
      expect(screen.getByRole('tab', { name: 'Impurity' })).toBeInTheDocument();
      expect(screen.getByRole('tab', { name: 'Downstream Yield' })).toBeInTheDocument();
    });

    it('renders PredictionForm with titer type by default', () => {
      mockUseBatchReturn = {
        data: makeBatchDetail(),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByTestId('prediction-form')).toHaveTextContent(
        'PredictionForm: BATCH-001 / titer',
      );
    });

    it('switches prediction type when clicking tabs', async () => {
      mockUseBatchReturn = {
        data: makeBatchDetail(),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();

      await userEvent.click(screen.getByRole('tab', { name: 'Viability' }));
      expect(screen.getByTestId('prediction-form')).toHaveTextContent(
        'PredictionForm: BATCH-001 / viability',
      );

      await userEvent.click(screen.getByRole('tab', { name: 'Impurity' }));
      expect(screen.getByTestId('prediction-form')).toHaveTextContent(
        'PredictionForm: BATCH-001 / impurity',
      );

      await userEvent.click(screen.getByRole('tab', { name: 'Downstream Yield' }));
      expect(screen.getByTestId('prediction-form')).toHaveTextContent(
        'PredictionForm: BATCH-001 / yield',
      );
    });

    it('navigates back to batch detail on back button click', async () => {
      mockUseBatchReturn = {
        data: makeBatchDetail(),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      await userEvent.click(screen.getByRole('button', { name: /batch detail/i }));
      expect(mockNavigate).toHaveBeenCalledWith('/bioprocess/batches/BATCH-001');
    });

    it('shows released status chip with success color', () => {
      mockUseBatchReturn = {
        data: makeBatchDetail({ quality_status: 'released' }),
        isLoading: false,
        isError: false,
        error: null,
        refetch: mockRefetchBatch,
      };

      renderPredictions();
      expect(screen.getByText('released')).toBeInTheDocument();
    });
  });
});
