/**
 * Backend service health monitoring service.
 *
 * Polls the backend health endpoint at a configurable interval and
 * tracks API error rates from performanceTracker metrics.
 *
 * Req 29.9, 29.10
 */

import { fetchHealth, type HealthData, type ServiceHealth } from '@/core/api/endpoints/health';
import { performanceTracker } from '@/core/monitoring/performanceTracker';

export type { HealthData, ServiceHealth };

export type OverallStatus = 'healthy' | 'degraded' | 'unhealthy';

export interface ApiErrorRate {
  /** Number of API errors in the window */
  errorCount: number;
  /** Total API calls in the window */
  totalCount: number;
  /** Error rate as a percentage (0-100) */
  rate: number;
}

export type HealthChangeCallback = (health: HealthData | null) => void;

const DEFAULT_POLL_INTERVAL_MS = 30_000;
const ERROR_WINDOW_MS = 5 * 60 * 1000; // 5 minutes

class HealthService {
  private latestHealth: HealthData | null = null;
  private pollTimer: ReturnType<typeof setInterval> | null = null;
  private listeners: Set<HealthChangeCallback> = new Set();
  private pollIntervalMs: number;

  constructor(pollIntervalMs = DEFAULT_POLL_INTERVAL_MS) {
    this.pollIntervalMs = pollIntervalMs;
  }

  /** Start polling the health endpoint. */
  start(): void {
    if (this.pollTimer) return;
    this.poll(); // immediate first check
    this.pollTimer = setInterval(() => this.poll(), this.pollIntervalMs);
  }

  /** Stop polling. */
  stop(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  /** Get the latest cached health status. */
  getHealthStatus(): HealthData | null {
    return this.latestHealth;
  }

  /**
   * Compute API error rate from performanceTracker metrics
   * over the last 5 minutes.
   */
  getApiErrorRate(): ApiErrorRate {
    const now = Date.now();
    const cutoff = now - ERROR_WINDOW_MS;
    const metrics = performanceTracker.getMetrics();

    let errorCount = 0;
    let totalCount = 0;

    for (const m of metrics) {
      if (m.type !== 'api-call') continue;
      const ts = new Date(m.timestamp).getTime();
      if (ts < cutoff) continue;

      totalCount++;
      const status = (m.meta?.status as number) ?? 0;
      if (status >= 400 || status === 0) {
        errorCount++;
      }
    }

    const rate = totalCount > 0 ? (errorCount / totalCount) * 100 : 0;
    return { errorCount, totalCount, rate };
  }

  /** Register a callback for health status changes. */
  onChange(cb: HealthChangeCallback): () => void {
    this.listeners.add(cb);
    return () => {
      this.listeners.delete(cb);
    };
  }

  /** Visible for testing — reset internal state. */
  _reset(): void {
    this.stop();
    this.latestHealth = null;
    this.listeners.clear();
  }

  private async poll(): Promise<void> {
    try {
      const health = await fetchHealth();
      this.latestHealth = health;
      this.notify(health);
    } catch {
      // On fetch failure, mark as unhealthy
      const unhealthy: HealthData = {
        status: 'unhealthy',
        services: {},
        uptime_seconds: 0,
        version: 'unknown',
      };
      this.latestHealth = unhealthy;
      this.notify(unhealthy);
    }
  }

  private notify(health: HealthData | null): void {
    for (const cb of this.listeners) {
      try {
        cb(health);
      } catch {
        // Listener errors should not break the service
      }
    }
  }
}

/** Singleton instance used across the app. */
export const healthService = new HealthService();
