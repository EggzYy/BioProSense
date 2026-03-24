import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  listBatches,
  getBatch,
  getProcessData,
  deleteBatch,
  type BatchListParams,
} from '@/core/api/endpoints/batches';
import { generateBatch, generateBulk } from '@/core/api/endpoints/synthetic';
import type {
  SyntheticBatchConfig,
  BatchGenerationResponse,
  BulkGenerationResponse,
} from '@/types';

// ---------------------------------------------------------------------------
// Caching strategy constants (Req 20.6)
//
// Different data types have different volatility:
// - Batch list: changes when new batches are created → 60s stale
// - Batch detail: rarely changes once created → 5min stale
// - Process data: immutable historical data → 10min stale
// ---------------------------------------------------------------------------
const BATCH_LIST_STALE = 60_000; // 60 seconds
const BATCH_LIST_GC = 5 * 60_000; // 5 minutes
const BATCH_DETAIL_STALE = 5 * 60_000; // 5 minutes
const BATCH_DETAIL_GC = 15 * 60_000; // 15 minutes
const PROCESS_DATA_STALE = 10 * 60_000; // 10 minutes
const PROCESS_DATA_GC = 30 * 60_000; // 30 minutes

/**
 * Hook for fetching paginated batch list with filtering.
 *
 * Uses React Query with a 60-second stale time (Req 12.10) and
 * 5-minute garbage-collection time (Req 20.6).
 */
export function useBatches(filters: BatchListParams = {}) {
  return useQuery({
    queryKey: ['batches', filters],
    queryFn: () => listBatches(filters),
    staleTime: BATCH_LIST_STALE,
    gcTime: BATCH_LIST_GC,
  });
}

/**
 * Hook for fetching a single batch's metadata.
 * Batch detail rarely changes once created — longer stale time (Req 13.1, 20.6).
 */
export function useBatch(batchId: string | undefined) {
  return useQuery({
    queryKey: ['batch', batchId],
    queryFn: () => getBatch(batchId!),
    enabled: !!batchId,
    staleTime: BATCH_DETAIL_STALE,
    gcTime: BATCH_DETAIL_GC,
  });
}

/**
 * Hook for fetching time-series process data for a batch.
 * Process data is immutable historical data — longest stale time (Req 13.2, 20.6).
 */
export function useProcessData(batchId: string | undefined, parameter?: string) {
  return useQuery({
    queryKey: ['processData', batchId, parameter],
    queryFn: () => getProcessData(batchId!, parameter),
    enabled: !!batchId,
    staleTime: PROCESS_DATA_STALE,
    gcTime: PROCESS_DATA_GC,
  });
}


/**
 * Hook for generating synthetic batches (single or bulk).
 *
 * Uses useMutation and invalidates the batch list cache on success.
 * Req 16.6
 */
export function useGenerateSynthetic() {
  const queryClient = useQueryClient();

  const single = useMutation<BatchGenerationResponse, Error, SyntheticBatchConfig>({
    mutationFn: (config) => generateBatch(config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['batches'] });
    },
  });

  const bulk = useMutation<
    BulkGenerationResponse,
    Error,
    { config: SyntheticBatchConfig; count: number }
  >({
    mutationFn: ({ config, count }) => generateBulk(config, count),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['batches'] });
    },
  });

  return { single, bulk };
}


/**
 * Hook for deleting a batch. Invalidates the batch list cache on success.
 */
export function useDeleteBatch() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, string>({
    mutationFn: (batchId) => deleteBatch(batchId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['batches'] });
    },
  });
}
