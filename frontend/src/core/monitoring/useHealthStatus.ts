/**
 * React hook for backend health status monitoring.
 *
 * Uses React Query to poll the health endpoint every 30s and
 * computes API error rate from performanceTracker metrics.
 *
 * Req 29.9, 29.10
 */

import { useQuery } from '@tanstack/react-query';
import { fetchHealth, type HealthData } from '@/core/api/endpoints/health';
import { healthService, type ApiErrorRate } from '@/core/monitoring/healthService';

export interface UseHealthStatusResult {
  health: HealthData | undefined;
  isLoading: boolean;
  isError: boolean;
  apiErrorRate: ApiErrorRate;
  refetch: () => void;
}

/**
 * Poll backend health every 30 seconds and compute API error rate.
 */
export function useHealthStatus(): UseHealthStatusResult {
  const { data, isLoading, isError, refetch } = useQuery<HealthData>({
    queryKey: ['health'],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
    staleTime: 25_000,
    retry: 1,
  });

  const apiErrorRate = healthService.getApiErrorRate();

  return {
    health: data,
    isLoading,
    isError,
    apiErrorRate,
    refetch: () => { refetch(); },
  };
}
