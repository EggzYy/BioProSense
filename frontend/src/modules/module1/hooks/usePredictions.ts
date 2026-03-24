import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  predictTiter,
  predictViability,
  classifyImpurity,
  predictDownstreamYield,
} from '@/core/api/endpoints/predictions';
import type {
  TiterPredictionResponse,
  ViabilityForecastResponse,
  ImpurityClassificationResponse,
  DownstreamYieldResponse,
} from '@/types';

const PREDICTION_STALE_TIME = 5 * 60_000; // 5 minutes
const PREDICTION_GC_TIME = 10 * 60_000; // 10 minutes

/**
 * Hook for triggering a titer prediction and caching the result.
 * Req 14.10
 */
export function useTiterPrediction(batchId: string | undefined, predictionDay: number | undefined) {
  return useQuery({
    queryKey: ['prediction', 'titer', batchId, predictionDay],
    queryFn: () => predictTiter(batchId!, predictionDay!),
    enabled: !!batchId && predictionDay != null && predictionDay > 0,
    staleTime: PREDICTION_STALE_TIME,
    gcTime: PREDICTION_GC_TIME,
  });
}

/**
 * Hook for triggering a viability forecast and caching the result.
 * Req 14.10
 */
export function useViabilityPrediction(batchId: string | undefined, currentDay: number | undefined) {
  return useQuery({
    queryKey: ['prediction', 'viability', batchId, currentDay],
    queryFn: () => predictViability(batchId!, currentDay!),
    enabled: !!batchId && currentDay != null && currentDay > 0,
    staleTime: PREDICTION_STALE_TIME,
    gcTime: PREDICTION_GC_TIME,
  });
}

/**
 * Hook for triggering an impurity classification and caching the result.
 * Req 14.10
 */
export function useImpurityClassification(batchId: string | undefined, predictionDay: number | undefined) {
  return useQuery({
    queryKey: ['prediction', 'impurity', batchId, predictionDay],
    queryFn: () => classifyImpurity(batchId!, predictionDay!),
    enabled: !!batchId && predictionDay != null && predictionDay > 0,
    staleTime: PREDICTION_STALE_TIME,
    gcTime: PREDICTION_GC_TIME,
  });
}

/**
 * Hook for triggering a downstream yield prediction and caching the result.
 * Req 14.10
 */
export function useDownstreamYieldPrediction(batchId: string | undefined, predictionDay: number | undefined) {
  return useQuery({
    queryKey: ['prediction', 'yield', batchId, predictionDay],
    queryFn: () => predictDownstreamYield(batchId!, predictionDay!),
    enabled: !!batchId && predictionDay != null && predictionDay > 0,
    staleTime: PREDICTION_STALE_TIME,
    gcTime: PREDICTION_GC_TIME,
  });
}

/**
 * Mutation hook for on-demand titer prediction.
 * Caches the result in the query cache for subsequent reads.
 */
export function useTiterPredictionMutation() {
  const queryClient = useQueryClient();
  return useMutation<TiterPredictionResponse, Error, { batchId: string; predictionDay: number }>({
    mutationFn: ({ batchId, predictionDay }) => predictTiter(batchId, predictionDay),
    onSuccess: (data, { batchId, predictionDay }) => {
      queryClient.setQueryData(['prediction', 'titer', batchId, predictionDay], data);
    },
  });
}

/**
 * Mutation hook for on-demand viability forecast.
 * Caches the result in the query cache for subsequent reads.
 */
export function useViabilityPredictionMutation() {
  const queryClient = useQueryClient();
  return useMutation<ViabilityForecastResponse, Error, { batchId: string; currentDay: number; forecastHours?: number }>({
    mutationFn: ({ batchId, currentDay, forecastHours }) => predictViability(batchId, currentDay, forecastHours),
    onSuccess: (data, { batchId, currentDay }) => {
      queryClient.setQueryData(['prediction', 'viability', batchId, currentDay], data);
    },
  });
}

/**
 * Mutation hook for on-demand impurity classification.
 * Caches the result in the query cache for subsequent reads.
 */
export function useImpurityClassificationMutation() {
  const queryClient = useQueryClient();
  return useMutation<ImpurityClassificationResponse, Error, { batchId: string; predictionDay: number }>({
    mutationFn: ({ batchId, predictionDay }) => classifyImpurity(batchId, predictionDay),
    onSuccess: (data, { batchId, predictionDay }) => {
      queryClient.setQueryData(['prediction', 'impurity', batchId, predictionDay], data);
    },
  });
}

/**
 * Mutation hook for on-demand downstream yield prediction.
 * Caches the result in the query cache for subsequent reads.
 */
export function useDownstreamYieldPredictionMutation() {
  const queryClient = useQueryClient();
  return useMutation<DownstreamYieldResponse, Error, { batchId: string; predictionDay: number }>({
    mutationFn: ({ batchId, predictionDay }) => predictDownstreamYield(batchId, predictionDay),
    onSuccess: (data, { batchId, predictionDay }) => {
      queryClient.setQueryData(['prediction', 'yield', batchId, predictionDay], data);
    },
  });
}
