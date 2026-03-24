/** Synthetic data generation API endpoint functions. */

import apiClient from '@/core/api/client';
import type {
  ApiResponse,
  SyntheticBatchConfig,
  BatchGenerationResponse,
  BulkGenerationResponse,
  ScenarioInfo,
  StreamStatusResponse,
} from '@/types';

export async function generateBatch(
  config: SyntheticBatchConfig,
): Promise<BatchGenerationResponse> {
  const { data } = await apiClient.post<ApiResponse<BatchGenerationResponse>>(
    '/api/v1/synthetic/batches',
    config,
    { timeout: 120_000 },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Batch generation failed');
}

export async function generateBulk(
  config: SyntheticBatchConfig,
  count: number,
): Promise<BulkGenerationResponse> {
  // Scale timeout: 120s per batch (generation + DB persistence is heavy)
  const timeoutMs = Math.max(120_000, count * 120_000);
  const { data } = await apiClient.post<ApiResponse<BulkGenerationResponse>>(
    '/api/v1/synthetic/batches/bulk',
    { config, count },
    { timeout: timeoutMs },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Bulk generation failed');
}

export async function getScenarios(): Promise<ScenarioInfo[]> {
  const { data } = await apiClient.get<ApiResponse<ScenarioInfo[]>>(
    '/api/v1/synthetic/scenarios',
  );
  return data.data ?? [];
}

export async function startStream(
  config: SyntheticBatchConfig,
  batchId: string,
): Promise<StreamStatusResponse> {
  const { data } = await apiClient.post<ApiResponse<StreamStatusResponse>>(
    '/api/v1/synthetic/stream/start',
    { config, batch_id: batchId },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Failed to start stream');
}

export async function stopStream(batchId: string): Promise<void> {
  await apiClient.post('/api/v1/synthetic/stream/stop', { batch_id: batchId });
}

export async function getStreamStatus(batchId: string): Promise<StreamStatusResponse> {
  const { data } = await apiClient.get<ApiResponse<StreamStatusResponse>>(
    `/api/v1/synthetic/batches/${batchId}/status`,
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Failed to get stream status');
}
