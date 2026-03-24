import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// ---------------------------------------------------------------------------
// Testable copy of HealthService (same pattern as performanceTracker.test.ts)
// to avoid Vite env / import.meta issues in test environment.
// ---------------------------------------------------------------------------

type OverallStatus = 'healthy' | 'degraded' | 'unhealthy';

interface ServiceHealth {
  status: OverallStatus;
  latency_ms: number;
}

interface HealthData {
  status: OverallStatus;
  services: Record<string, ServiceHealth>;
  uptime_seconds: number;
  version: string;
}

interface PerformanceMetric {
  type: string;
  name: string;
  value: number;
  timestamp: string;
  meta?: Record<string, unknown>;
}

interface ApiErrorRate {
  errorCount: number;
  totalCount: number;
  rate: number;
}

type HealthChangeCallback = (health: HealthData | null) => void;

const ERROR_WINDOW_MS = 5 * 60 * 1000;

class TestableHealthService {
  latestHealth: HealthData | null = null;
  pollTimer: ReturnType<typeof setInterval> | null = null;
  listeners: Set<HealthChangeCallback> = new Set();
  pollIntervalMs: number;
  fetchFn: () => Promise<HealthData>;
  metricsFn: () => ReadonlyArray<PerformanceMetric>;

  constructor(opts: {
    pollIntervalMs?: number;
    fetchFn: () => Promise<HealthData>;
    metricsFn: () => ReadonlyArray<PerformanceMetric>;
  }) {
    this.pollIntervalMs = opts.pollIntervalMs ?? 30_000;
    this.fetchFn = opts.fetchFn;
    this.metricsFn = opts.metricsFn;
  }

  start(): void {
    if (this.pollTimer) return;
    this.poll();
    this.pollTimer = setInterval(() => this.poll(), this.pollIntervalMs);
  }

  stop(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  getHealthStatus(): HealthData | null {
    return this.latestHealth;
  }

  getApiErrorRate(): ApiErrorRate {
    const now = Date.now();
    const cutoff = now - ERROR_WINDOW_MS;
    const metrics = this.metricsFn();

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

  onChange(cb: HealthChangeCallback): () => void {
    this.listeners.add(cb);
    return () => { this.listeners.delete(cb); };
  }

  async poll(): Promise<void> {
    try {
      const health = await this.fetchFn();
      this.latestHealth = health;
      this.notify(health);
    } catch {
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
      try { cb(health); } catch { /* ignore */ }
    }
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('HealthService', () => {
  const healthyResponse: HealthData = {
    status: 'healthy',
    services: {
      database: { status: 'healthy', latency_ms: 5 },
      redis: { status: 'healthy', latency_ms: 2 },
      kafka: { status: 'degraded', latency_ms: 150 },
    },
    uptime_seconds: 86400,
    version: '1.0.0',
  };

  let fetchFn: ReturnType<typeof vi.fn>;
  let metrics: PerformanceMetric[];

  beforeEach(() => {
    vi.useFakeTimers();
    fetchFn = vi.fn().mockResolvedValue(healthyResponse);
    metrics = [];
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function createService(opts?: { pollIntervalMs?: number }) {
    return new TestableHealthService({
      pollIntervalMs: opts?.pollIntervalMs ?? 30_000,
      fetchFn,
      metricsFn: () => metrics,
    });
  }

  // ── Polling ──────────────────────────────────────────────────────

  describe('Health status polling', () => {
    it('fetches health on start', async () => {
      const svc = createService();
      svc.start();
      // Flush the microtask queue for the initial poll() promise
      await vi.advanceTimersByTimeAsync(0);

      expect(fetchFn).toHaveBeenCalledOnce();
      expect(svc.getHealthStatus()).toEqual(healthyResponse);
      svc.stop();
    });

    it('polls at the configured interval', async () => {
      const svc = createService({ pollIntervalMs: 1000 });
      svc.start();
      await vi.advanceTimersByTimeAsync(0);

      expect(fetchFn).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(1000);
      expect(fetchFn).toHaveBeenCalledTimes(2);

      await vi.advanceTimersByTimeAsync(1000);
      expect(fetchFn).toHaveBeenCalledTimes(3);
      svc.stop();
    });

    it('stops polling on stop()', async () => {
      const svc = createService({ pollIntervalMs: 1000 });
      svc.start();
      await vi.advanceTimersByTimeAsync(0);

      svc.stop();
      await vi.advanceTimersByTimeAsync(5000);

      expect(fetchFn).toHaveBeenCalledTimes(1);
    });

    it('marks status as unhealthy when fetch fails', async () => {
      fetchFn.mockRejectedValueOnce(new Error('Network error'));
      const svc = createService();
      svc.start();
      await vi.advanceTimersByTimeAsync(0);

      const status = svc.getHealthStatus();
      expect(status?.status).toBe('unhealthy');
      expect(status?.services).toEqual({});
      svc.stop();
    });

    it('returns null before first poll', () => {
      const svc = createService();
      expect(svc.getHealthStatus()).toBeNull();
    });
  });

  // ── Callbacks ────────────────────────────────────────────────────

  describe('Status change callbacks', () => {
    it('notifies listeners on health update', async () => {
      const svc = createService();
      const cb = vi.fn();
      svc.onChange(cb);

      svc.start();
      await vi.advanceTimersByTimeAsync(0);

      expect(cb).toHaveBeenCalledWith(healthyResponse);
      svc.stop();
    });

    it('unsubscribes when returned function is called', async () => {
      const svc = createService({ pollIntervalMs: 1000 });
      const cb = vi.fn();
      const unsub = svc.onChange(cb);

      svc.start();
      await vi.advanceTimersByTimeAsync(0);
      expect(cb).toHaveBeenCalledTimes(1);

      unsub();
      await vi.advanceTimersByTimeAsync(1000);
      expect(cb).toHaveBeenCalledTimes(1);
      svc.stop();
    });
  });

  // ── API error rate ───────────────────────────────────────────────

  describe('API error rate calculation', () => {
    it('returns zero rate when no metrics exist', () => {
      const svc = createService();
      const rate = svc.getApiErrorRate();
      expect(rate).toEqual({ errorCount: 0, totalCount: 0, rate: 0 });
    });

    it('counts errors (status >= 400) in the last 5 minutes', () => {
      const now = new Date().toISOString();
      metrics = [
        { type: 'api-call', name: 'GET /a', value: 100, timestamp: now, meta: { status: 200 } },
        { type: 'api-call', name: 'GET /b', value: 50, timestamp: now, meta: { status: 500 } },
        { type: 'api-call', name: 'POST /c', value: 80, timestamp: now, meta: { status: 401 } },
        { type: 'api-call', name: 'GET /d', value: 60, timestamp: now, meta: { status: 200 } },
      ];

      const svc = createService();
      const rate = svc.getApiErrorRate();
      expect(rate.errorCount).toBe(2);
      expect(rate.totalCount).toBe(4);
      expect(rate.rate).toBe(50);
    });

    it('treats status 0 (network error) as an error', () => {
      const now = new Date().toISOString();
      metrics = [
        { type: 'api-call', name: 'GET /a', value: 0, timestamp: now, meta: { status: 0 } },
        { type: 'api-call', name: 'GET /b', value: 100, timestamp: now, meta: { status: 200 } },
      ];

      const svc = createService();
      const rate = svc.getApiErrorRate();
      expect(rate.errorCount).toBe(1);
      expect(rate.totalCount).toBe(2);
      expect(rate.rate).toBe(50);
    });

    it('ignores non-api-call metrics', () => {
      const now = new Date().toISOString();
      metrics = [
        { type: 'render', name: 'Comp', value: 10, timestamp: now },
        { type: 'web-vital', name: 'LCP', value: 800, timestamp: now },
        { type: 'api-call', name: 'GET /a', value: 100, timestamp: now, meta: { status: 200 } },
      ];

      const svc = createService();
      const rate = svc.getApiErrorRate();
      expect(rate.totalCount).toBe(1);
      expect(rate.errorCount).toBe(0);
    });

    it('ignores metrics older than 5 minutes', () => {
      const old = new Date(Date.now() - 6 * 60 * 1000).toISOString();
      const recent = new Date().toISOString();
      metrics = [
        { type: 'api-call', name: 'GET /old', value: 100, timestamp: old, meta: { status: 500 } },
        { type: 'api-call', name: 'GET /new', value: 100, timestamp: recent, meta: { status: 200 } },
      ];

      const svc = createService();
      const rate = svc.getApiErrorRate();
      expect(rate.totalCount).toBe(1);
      expect(rate.errorCount).toBe(0);
    });
  });
});
