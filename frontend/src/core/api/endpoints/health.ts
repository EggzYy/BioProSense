/** Health check API endpoint function. */

import apiClient from '@/core/api/client';
import type { ApiResponse } from '@/types';

export interface ServiceHealth {
  status: 'healthy' | 'degraded' | 'unhealthy';
  latency_ms: number;
}

export interface HealthData {
  status: 'healthy' | 'degraded' | 'unhealthy';
  services: Record<string, ServiceHealth>;
  uptime_seconds: number;
  version: string;
}

/**
 * Fetch backend health status from GET /health.
 */
export async function fetchHealth(): Promise<HealthData> {
  const { data } = await apiClient.get<ApiResponse<HealthData>>(
    'http://localhost:8000/health',
    { timeout: 10_000 },
  );
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Health check failed');
}
