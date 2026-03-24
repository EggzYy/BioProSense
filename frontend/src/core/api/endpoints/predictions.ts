/** Prediction API endpoint functions. */

import apiClient from '@/core/api/client';
import type {
  ApiResponse,
  TiterPredictionResponse,
  ViabilityForecastResponse,
  ImpurityClassificationResponse,
  DownstreamYieldResponse,
} from '@/types';

export async function predictTiter(
  batchId: string,
  predictionDay: number,
): Promise<TiterPredictionResponse> {
  const { data } = await apiClient.post<ApiResponse<TiterPredictionResponse>>(
    '/api/v1/predict/titer',
    { batch_id: batchId, prediction_day: predictionDay },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Titer prediction failed');
}

export async function predictViability(
  batchId: string,
  currentDay: number,
  forecastHours = 48,
): Promise<ViabilityForecastResponse> {
  const { data } = await apiClient.post<ApiResponse<ViabilityForecastResponse>>(
    '/api/v1/predict/viability',
    { batch_id: batchId, current_day: currentDay, forecast_hours: forecastHours },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Viability prediction failed');
}

export async function classifyImpurity(
  batchId: string,
  predictionDay: number,
): Promise<ImpurityClassificationResponse> {
  const { data } = await apiClient.post<ApiResponse<ImpurityClassificationResponse>>(
    '/api/v1/predict/impurity',
    { batch_id: batchId, prediction_day: predictionDay },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Impurity classification failed');
}

export async function predictDownstreamYield(
  batchId: string,
  predictionDay: number,
): Promise<DownstreamYieldResponse> {
  const { data } = await apiClient.post<ApiResponse<DownstreamYieldResponse>>(
    '/api/v1/predict/downstream-yield',
    { batch_id: batchId, prediction_day: predictionDay },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Downstream yield prediction failed');
}
