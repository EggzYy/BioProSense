import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PredictionForm } from './PredictionForm';
import type {
  TiterPredictionResponse,
  ImpurityClassificationResponse,
  DownstreamYieldResponse,
} from '@/types';

/* ------------------------------------------------------------------ */
/*  Mocks                                                              */
/* ------------------------------------------------------------------ */

const mockTiterMutate = vi.fn();
const mockViabilityMutate = vi.fn();
const mockImpurityMutate = vi.fn();
const mockYieldMutate = vi.fn();

let titerState = { isPending: false, error: null as Error | null };
let viabilityState = { isPending: false, error: null as Error | null };
let impurityState = { isPending: false, error: null as Error | null };
let yieldState = { isPending: false, error: null as Error | null };

vi.mock('../hooks/usePredictions', () => ({
  useTiterPredictionMutation: () => ({ mutate: mockTiterMutate, ...titerState }),
  useViabilityPredictionMutation: () => ({ mutate: mockViabilityMutate, ...viabilityState }),
  useImpurityClassificationMutation: () => ({ mutate: mockImpurityMutate, ...impurityState }),
  useDownstreamYieldPredictionMutation: () => ({ mutate: mockYieldMutate, ...yieldState }),
}));

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderForm(props: { batchId: string; predictionType: 'titer' | 'viability' | 'impurity' | 'yield' }) {
  const qc = createQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <PredictionForm {...props} />
    </QueryClientProvider>,
  );
}

/* ------------------------------------------------------------------ */
/*  Tests                                                              */
/* ------------------------------------------------------------------ */

describe('PredictionForm', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    titerState = { isPending: false, error: null };
    viabilityState = { isPending: false, error: null };
    impurityState = { isPending: false, error: null };
    yieldState = { isPending: false, error: null };
  });

  it('renders titer prediction form with day selector', () => {
    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });
    expect(screen.getByText('Titer Prediction')).toBeInTheDocument();
    expect(screen.getByLabelText('Prediction Day')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /predict/i })).toBeInTheDocument();
  });

  it('renders day selector for viability prediction', () => {
    renderForm({ batchId: 'BATCH-001', predictionType: 'viability' });
    expect(screen.getByText('Viability Forecast')).toBeInTheDocument();
    expect(screen.getByLabelText('Current Day')).toBeInTheDocument();
  });

  it('renders day selector for impurity prediction', () => {
    renderForm({ batchId: 'BATCH-001', predictionType: 'impurity' });
    expect(screen.getByText('Impurity Classification')).toBeInTheDocument();
    expect(screen.getByLabelText('Prediction Day')).toBeInTheDocument();
  });

  it('renders day selector for yield prediction', () => {
    renderForm({ batchId: 'BATCH-001', predictionType: 'yield' });
    expect(screen.getByText('Downstream Yield Prediction')).toBeInTheDocument();
    expect(screen.getByLabelText('Prediction Day')).toBeInTheDocument();
  });

  it('calls titer mutation with batchId and predictionDay on click', async () => {
    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));
    expect(mockTiterMutate).toHaveBeenCalledWith(
      { batchId: 'BATCH-001', predictionDay: 7 },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it('calls viability mutation with batchId and currentDay on click', async () => {
    renderForm({ batchId: 'BATCH-002', predictionType: 'viability' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));
    expect(mockViabilityMutate).toHaveBeenCalledWith(
      { batchId: 'BATCH-002', currentDay: 7 },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it('calls impurity mutation with batchId and predictionDay on click', async () => {
    renderForm({ batchId: 'BATCH-003', predictionType: 'impurity' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));
    expect(mockImpurityMutate).toHaveBeenCalledWith(
      { batchId: 'BATCH-003', predictionDay: 7 },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it('calls yield mutation with batchId and predictionDay on click', async () => {
    renderForm({ batchId: 'BATCH-004', predictionType: 'yield' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));
    expect(mockYieldMutate).toHaveBeenCalledWith(
      { batchId: 'BATCH-004', predictionDay: 7 },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it('shows loading spinner when prediction is pending', () => {
    titerState = { isPending: true, error: null };
    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });
    expect(screen.getByText('Running prediction model…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /predicting/i })).toBeDisabled();
  });

  it('shows error alert when prediction fails', () => {
    titerState = { isPending: false, error: new Error('Model not available') };
    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });
    expect(screen.getByText('Prediction failed')).toBeInTheDocument();
    expect(screen.getByText('Model not available')).toBeInTheDocument();
  });

  it('displays titer results when mutation succeeds', async () => {
    const titerResult: TiterPredictionResponse = {
      predicted_titer_g_l: 4.25,
      confidence_interval_90: [3.80, 4.70],
      model_version: 'v1.2.0',
      feature_importances: { VCD_peak: 0.35, glucose_consumed: 0.25, pH_mean: 0.15 },
    };

    mockTiterMutate.mockImplementation((_args: unknown, opts: { onSuccess: (d: TiterPredictionResponse) => void }) => {
      opts.onSuccess(titerResult);
    });

    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));

    await waitFor(() => {
      expect(screen.getByText('4.25 g/L')).toBeInTheDocument();
      expect(screen.getByText(/3\.80 g\/L/)).toBeInTheDocument();
      expect(screen.getByText(/4\.70 g\/L/)).toBeInTheDocument();
      expect(screen.getByText('Model: v1.2.0')).toBeInTheDocument();
      expect(screen.getByText('Feature Importance')).toBeInTheDocument();
      expect(screen.getByText('VCD_peak')).toBeInTheDocument();
    });
  });

  it('displays impurity results with risk class chip', async () => {
    const impurityResult: ImpurityClassificationResponse = {
      batch_id: 'BATCH-001',
      risk_class: 'low',
      probability: 0.85,
      hcp_predicted_ppm: 120.5,
      aggregates_predicted_pct: 1.2,
      model_version: 'v2.0.0',
    };

    mockImpurityMutate.mockImplementation((_args: unknown, opts: { onSuccess: (d: ImpurityClassificationResponse) => void }) => {
      opts.onSuccess(impurityResult);
    });

    renderForm({ batchId: 'BATCH-001', predictionType: 'impurity' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));

    await waitFor(() => {
      expect(screen.getByText('low')).toBeInTheDocument();
      expect(screen.getByText('85.0%')).toBeInTheDocument();
      expect(screen.getByText('120.50 ppm')).toBeInTheDocument();
      expect(screen.getByText('Model: v2.0.0')).toBeInTheDocument();
    });
  });

  it('displays yield results with bottleneck step', async () => {
    const yieldResult: DownstreamYieldResponse = {
      batch_id: 'BATCH-001',
      predicted_yield_pct: 78.5,
      confidence_interval_90: [72.0, 85.0],
      bottleneck_step: 'Protein A Chromatography',
      model_version: 'v1.0.0',
    };

    mockYieldMutate.mockImplementation((_args: unknown, opts: { onSuccess: (d: DownstreamYieldResponse) => void }) => {
      opts.onSuccess(yieldResult);
    });

    renderForm({ batchId: 'BATCH-001', predictionType: 'yield' });
    await userEvent.click(screen.getByRole('button', { name: /predict/i }));

    await waitFor(() => {
      expect(screen.getByText('78.5%')).toBeInTheDocument();
      expect(screen.getByText('Protein A Chromatography')).toBeInTheDocument();
      expect(screen.getByText('Model: v1.0.0')).toBeInTheDocument();
    });
  });

  it('shows retry button in error alert that re-triggers prediction', async () => {
    titerState = { isPending: false, error: new Error('Timeout') };
    renderForm({ batchId: 'BATCH-001', predictionType: 'titer' });

    await userEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(mockTiterMutate).toHaveBeenCalled();
  });
});
