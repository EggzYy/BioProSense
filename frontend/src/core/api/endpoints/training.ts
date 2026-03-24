/** Training API endpoint functions. */

import apiClient from '@/core/api/client';
import { type AxiosError } from 'axios';
import type {
  ApiResponse,
  TrainingJob,
  ModelInfo,
  TrainModelRequest,
  TrainingBatchInfo,
} from '@/types';

export async function startTrainingJob(
  request: TrainModelRequest,
): Promise<TrainingJob> {
  try {
    const { data } = await apiClient.post<ApiResponse<TrainingJob>>(
      '/api/v1/training/jobs',
      request,
      { timeout: 30_000 },
    );
    if (data.success && data.data) return data.data;
    throw new Error(data.error ?? 'Failed to start training job');
  } catch (err) {
    // Extract the backend error message from the API envelope on non-2xx
    const axiosErr = err as AxiosError<ApiResponse>;
    if (axiosErr.response?.data?.error) {
      throw new Error(axiosErr.response.data.error);
    }
    throw err;
  }
}

export async function listTrainingJobs(): Promise<TrainingJob[]> {
  const { data } = await apiClient.get<ApiResponse<TrainingJob[]>>(
    '/api/v1/training/jobs',
  );
  return data.data ?? [];
}

export async function getTrainingJob(jobId: string): Promise<TrainingJob> {
  const { data } = await apiClient.get<ApiResponse<TrainingJob>>(
    `/api/v1/training/jobs/${jobId}`,
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Training job not found');
}

export async function listModelInfo(): Promise<ModelInfo[]> {
  const { data } = await apiClient.get<ApiResponse<ModelInfo[]>>(
    '/api/v1/training/models',
  );
  return data.data ?? [];
}

export async function listTrainingBatches(
  dataSource: string,
): Promise<TrainingBatchInfo[]> {
  const { data } = await apiClient.get<ApiResponse<TrainingBatchInfo[]>>(
    `/api/v1/training/batches`,
    { params: { data_source: dataSource } },
  );
  return data.data ?? [];
}


export interface MlflowStatus {
  reachable: boolean;
  tracking_uri: string;
}

export async function getMlflowStatus(): Promise<MlflowStatus> {
  const { data } = await apiClient.get<ApiResponse<MlflowStatus>>(
    '/api/v1/training/mlflow-status',
  );
  return data.data ?? { reachable: false, tracking_uri: '' };
}
