/** Batch API endpoint functions. */

import apiClient from '@/core/api/client';
import type {
  ApiResponse,
  Batch,
  BatchDetailResponse,
  ProcessDataPoint,
  BatchComparisonResponse,
  PaginationMeta,
} from '@/types';

export interface BatchListParams {
  page?: number;
  limit?: number;
  facility?: string;
  product?: string;
  start_date?: string;
  end_date?: string;
  show_synthetic?: boolean;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
}

export interface BatchListResult {
  batches: Batch[];
  meta: PaginationMeta;
}

export async function listBatches(params: BatchListParams = {}): Promise<BatchListResult> {
  const { data } = await apiClient.get<ApiResponse<Batch[]>>('/api/v1/bioprocess/batches', {
    params,
  });
  return {
    batches: data.data ?? [],
    meta: data.meta ?? { total: 0, page: 1, limit: 25 },
  };
}

export async function getBatch(batchId: string): Promise<BatchDetailResponse> {
  const { data } = await apiClient.get<ApiResponse<BatchDetailResponse>>(
    `/api/v1/bioprocess/batches/${batchId}`,
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Failed to fetch batch');
}

export async function getProcessData(
  batchId: string,
  parameter?: string,
): Promise<ProcessDataPoint[]> {
  const { data } = await apiClient.get<ApiResponse<ProcessDataPoint[]>>(
    `/api/v1/bioprocess/batches/${batchId}/process-data`,
    { params: parameter ? { parameter } : undefined },
  );
  return data.data ?? [];
}

export async function compareBatches(
  batchIds: string[],
  referenceBatchId?: string,
): Promise<BatchComparisonResponse> {
  const { data } = await apiClient.post<ApiResponse<BatchComparisonResponse>>(
    '/api/v1/bioprocess/batches/compare',
    { batch_ids: batchIds, reference_batch_id: referenceBatchId },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Batch comparison failed');
}

export async function deleteBatch(batchId: string): Promise<void> {
  const { data } = await apiClient.delete<ApiResponse<unknown>>(
    `/api/v1/bioprocess/batches/${batchId}`,
  );
  if (!data.success) throw new Error(data.error ?? 'Failed to delete batch');
}
