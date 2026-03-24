import { renderHook, waitFor, act } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, type ReactNode } from 'react';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import {
  useTiterPrediction,
  useViabilityPrediction,
  useImpurityClassification,
  useDownstreamYieldPrediction,
  useTiterPredictionMutation,
  useViabilityPredictionMutation,
  useImpurityClassificationMutation,
  useDownstreamYieldPredictionMutation,
} from './usePredictions';

vi.mock('@/core/api/endpoints/predictions', () => ({
  predictTiter: vi.fn(),
  predictViability: vi.fn(),
  classifyImpurity: vi.fn(),
  predictDownstreamYield: vi.fn(),
}));

import {
  predictTiter,
  predictViability,
  classifyImpurity,
  predictDownstreamYield,
} from '@/core/api/endpoints/predictions';

const mockPredictTiter = vi.mocked(predictTiter);
const mockPredictViability = vi.mocked(predictViability);
const mockClassifyImpurity = vi.mocked(classifyImpurity);
const mockPredictDownstreamYield = vi.mocked(predictDownstreamYield);

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: queryClient }, children);
}

describe('useTiterPrediction', () => {
  beforeEach(() => vi.clearAllMocks());

  it('fetches titer prediction when enabled', async () => {
    mockPredictTiter.mockResolvedValueOnce({
      predicted_titer_g_l: 4.2,
      confidence_interval_90: [3.8, 4.6],
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useTiterPrediction('B-001', 7), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictTiter).toHaveBeenCalledWith('B-001', 7);
    expect(result.current.data?.predicted_titer_g_l).toBe(4.2);
  });

  it('does not fetch when batchId is undefined', () => {
    const { result } = renderHook(() => useTiterPrediction(undefined, 7), {
      wrapper: createWrapper(),
    });
    expect(result.current.fetchStatus).toBe('idle');
    expect(mockPredictTiter).not.toHaveBeenCalled();
  });

  it('does not fetch when predictionDay is undefined', () => {
    const { result } = renderHook(() => useTiterPrediction('B-001', undefined), {
      wrapper: createWrapper(),
    });
    expect(result.current.fetchStatus).toBe('idle');
  });

  it('exposes error state on failure', async () => {
    mockPredictTiter.mockRejectedValueOnce(new Error('Prediction failed'));

    const { result } = renderHook(() => useTiterPrediction('B-001', 7), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeDefined();
  });
});

describe('useViabilityPrediction', () => {
  beforeEach(() => vi.clearAllMocks());

  it('fetches viability forecast when enabled', async () => {
    mockPredictViability.mockResolvedValueOnce({
      batch_id: 'B-001',
      forecast_days: [1, 2, 3],
      predicted_viability_pct: [95, 90, 85],
      lower_bound: [93, 88, 82],
      upper_bound: [97, 92, 88],
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useViabilityPrediction('B-001', 7), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictViability).toHaveBeenCalledWith('B-001', 7);
    expect(result.current.data?.predicted_viability_pct).toEqual([95, 90, 85]);
  });

  it('does not fetch when batchId is undefined', () => {
    const { result } = renderHook(() => useViabilityPrediction(undefined, 7), {
      wrapper: createWrapper(),
    });
    expect(result.current.fetchStatus).toBe('idle');
  });
});

describe('useImpurityClassification', () => {
  beforeEach(() => vi.clearAllMocks());

  it('fetches impurity classification when enabled', async () => {
    mockClassifyImpurity.mockResolvedValueOnce({
      batch_id: 'B-001',
      risk_class: 'low',
      probability: 0.85,
      hcp_predicted_ppm: 120,
      aggregates_predicted_pct: 0.5,
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useImpurityClassification('B-001', 7), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockClassifyImpurity).toHaveBeenCalledWith('B-001', 7);
    expect(result.current.data?.risk_class).toBe('low');
  });
});

describe('useDownstreamYieldPrediction', () => {
  beforeEach(() => vi.clearAllMocks());

  it('fetches downstream yield prediction when enabled', async () => {
    mockPredictDownstreamYield.mockResolvedValueOnce({
      batch_id: 'B-001',
      predicted_yield_pct: 78.5,
      confidence_interval_90: [72, 85],
      bottleneck_step: 'Protein A Chromatography',
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useDownstreamYieldPrediction('B-001', 7), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictDownstreamYield).toHaveBeenCalledWith('B-001', 7);
    expect(result.current.data?.predicted_yield_pct).toBe(78.5);
  });
});

describe('useTiterPredictionMutation', () => {
  beforeEach(() => vi.clearAllMocks());

  it('calls predictTiter and caches result on success', async () => {
    const titerResult = {
      predicted_titer_g_l: 4.2,
      confidence_interval_90: [3.8, 4.6] as [number, number],
      model_version: 'v1.0',
    };
    mockPredictTiter.mockResolvedValueOnce(titerResult);

    const wrapper = createWrapper();
    const { result } = renderHook(() => useTiterPredictionMutation(), { wrapper });

    await act(async () => {
      result.current.mutate({ batchId: 'B-001', predictionDay: 7 });
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictTiter).toHaveBeenCalledWith('B-001', 7);
    expect(result.current.data?.predicted_titer_g_l).toBe(4.2);
  });

  it('exposes error on mutation failure', async () => {
    mockPredictTiter.mockRejectedValueOnce(new Error('API error'));

    const { result } = renderHook(() => useTiterPredictionMutation(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      result.current.mutate({ batchId: 'B-001', predictionDay: 7 });
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});

describe('useViabilityPredictionMutation', () => {
  beforeEach(() => vi.clearAllMocks());

  it('calls predictViability and caches result', async () => {
    mockPredictViability.mockResolvedValueOnce({
      batch_id: 'B-001',
      forecast_days: [1, 2],
      predicted_viability_pct: [95, 90],
      lower_bound: [93, 88],
      upper_bound: [97, 92],
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useViabilityPredictionMutation(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      result.current.mutate({ batchId: 'B-001', currentDay: 7 });
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictViability).toHaveBeenCalledWith('B-001', 7, undefined);
  });
});

describe('useImpurityClassificationMutation', () => {
  beforeEach(() => vi.clearAllMocks());

  it('calls classifyImpurity and caches result', async () => {
    mockClassifyImpurity.mockResolvedValueOnce({
      batch_id: 'B-001',
      risk_class: 'medium',
      probability: 0.65,
      hcp_predicted_ppm: 200,
      aggregates_predicted_pct: 1.2,
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useImpurityClassificationMutation(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      result.current.mutate({ batchId: 'B-001', predictionDay: 7 });
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockClassifyImpurity).toHaveBeenCalledWith('B-001', 7);
  });
});

describe('useDownstreamYieldPredictionMutation', () => {
  beforeEach(() => vi.clearAllMocks());

  it('calls predictDownstreamYield and caches result', async () => {
    mockPredictDownstreamYield.mockResolvedValueOnce({
      batch_id: 'B-001',
      predicted_yield_pct: 80,
      confidence_interval_90: [75, 85],
      bottleneck_step: 'Filtration',
      model_version: 'v1.0',
    });

    const { result } = renderHook(() => useDownstreamYieldPredictionMutation(), {
      wrapper: createWrapper(),
    });

    await act(async () => {
      result.current.mutate({ batchId: 'B-001', predictionDay: 7 });
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockPredictDownstreamYield).toHaveBeenCalledWith('B-001', 7);
  });
});
