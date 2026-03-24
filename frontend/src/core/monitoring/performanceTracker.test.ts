import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// ---------------------------------------------------------------------------
// Testable copy of PerformanceTracker (same pattern as errorLogger.test.ts)
// so we can control env-like behaviour per test without Vite env stubbing.
// ---------------------------------------------------------------------------

type MetricType = 'web-vital' | 'page-load' | 'api-call' | 'render';

interface PerformanceMetric {
  type: MetricType;
  name: string;
  value: number;
  timestamp: string;
  meta?: Record<string, unknown>;
}

class TestablePerformanceTracker {
  metrics: PerformanceMetric[] = [];
  maxMetrics: number;
  pendingSend: PerformanceMetric[] = [];
  debugEnabled: boolean;
  endpoint: string | undefined;
  initialized = false;

  constructor(opts: { maxMetrics?: number; debug?: boolean; endpoint?: string } = {}) {
    this.maxMetrics = opts.maxMetrics ?? 500;
    this.debugEnabled = opts.debug ?? false;
    this.endpoint = opts.endpoint;
  }

  // Simulate the public API surface of the real tracker

  trackApiCall(url: string, method: string, durationMs: number, status: number): void {
    this.record({
      type: 'api-call',
      name: `${method.toUpperCase()} ${url}`,
      value: durationMs,
      timestamp: new Date().toISOString(),
      meta: { url, method, status },
    });
  }

  trackRender(componentName: string, durationMs: number): void {
    this.record({
      type: 'render',
      name: componentName,
      value: durationMs,
      timestamp: new Date().toISOString(),
    });
  }

  getMetrics(): ReadonlyArray<PerformanceMetric> {
    return this.metrics;
  }

  /** Simulate Web Vital recording (called by observers in real code). */
  recordWebVital(name: string, value: number): void {
    this.record({
      type: 'web-vital',
      name,
      value,
      timestamp: new Date().toISOString(),
    });
  }

  /** Simulate page load recording. */
  recordPageLoad(value: number, meta?: Record<string, unknown>): void {
    this.record({
      type: 'page-load',
      name: 'page-load',
      value,
      timestamp: new Date().toISOString(),
      meta,
    });
  }

  flushToEndpoint(): void {
    if (!this.endpoint || this.pendingSend.length === 0) return;
    const batch = this.pendingSend.splice(0);
    fetch(this.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ metrics: batch }),
    }).catch(() => {});
  }

  private record(metric: PerformanceMetric): void {
    this.metrics.push(metric);
    if (this.metrics.length > this.maxMetrics) {
      this.metrics.shift();
    }
    if (this.debugEnabled) {
      console.debug('[PerfTracker]', metric.name, `${metric.value.toFixed(2)}ms`, metric);
    }
    if (this.endpoint) {
      this.pendingSend.push(metric);
    }
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('PerformanceTracker', () => {
  let debugSpy: ReturnType<typeof vi.spyOn>;
  let fetchSpy: ReturnType<typeof vi.spyOn> & { mock: { calls: unknown[][] } };

  beforeEach(() => {
    debugSpy = vi.spyOn(console, 'debug').mockImplementation(() => {});
    fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response()) as typeof fetchSpy;
  });

  afterEach(() => {
    debugSpy.mockRestore();
    fetchSpy.mockRestore();
  });

  // ── Web Vitals metric collection ─────────────────────────────────

  describe('Web Vitals tracking', () => {
    it('records LCP metric', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.recordWebVital('LCP', 1200);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].type).toBe('web-vital');
      expect(metrics[0].name).toBe('LCP');
      expect(metrics[0].value).toBe(1200);
    });

    it('records FID metric', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.recordWebVital('FID', 50);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].name).toBe('FID');
      expect(metrics[0].value).toBe(50);
    });

    it('records CLS metric', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.recordWebVital('CLS', 0.05);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].name).toBe('CLS');
      expect(metrics[0].value).toBe(0.05);
    });

    it('records multiple web vitals', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.recordWebVital('LCP', 1200);
      tracker.recordWebVital('FID', 50);
      tracker.recordWebVital('CLS', 0.1);

      expect(tracker.getMetrics()).toHaveLength(3);
    });
  });

  // ── API call tracking ────────────────────────────────────────────

  describe('API call tracking', () => {
    it('records API call with url, method, duration, and status', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/api/v1/batches', 'get', 150, 200);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].type).toBe('api-call');
      expect(metrics[0].name).toBe('GET /api/v1/batches');
      expect(metrics[0].value).toBe(150);
      expect(metrics[0].meta).toEqual({ url: '/api/v1/batches', method: 'get', status: 200 });
    });

    it('uppercases the HTTP method in the metric name', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/api/v1/synthetic/batches', 'post', 300, 201);

      expect(tracker.getMetrics()[0].name).toBe('POST /api/v1/synthetic/batches');
    });

    it('tracks failed API calls (non-200 status)', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/api/v1/auth/login', 'post', 80, 401);

      const m = tracker.getMetrics()[0];
      expect(m.meta?.status).toBe(401);
    });
  });

  // ── Render tracking ──────────────────────────────────────────────

  describe('Render tracking', () => {
    it('records component render time', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackRender('BatchList', 25);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].type).toBe('render');
      expect(metrics[0].name).toBe('BatchList');
      expect(metrics[0].value).toBe(25);
    });

    it('records multiple render metrics', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackRender('BatchList', 25);
      tracker.trackRender('ParameterChart', 40);

      expect(tracker.getMetrics()).toHaveLength(2);
    });
  });

  // ── Metrics retrieval ────────────────────────────────────────────

  describe('Metrics retrieval', () => {
    it('returns empty array when no metrics recorded', () => {
      const tracker = new TestablePerformanceTracker();
      expect(tracker.getMetrics()).toEqual([]);
    });

    it('returns all recorded metrics in order', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/a', 'get', 10, 200);
      tracker.trackRender('Comp', 5);
      tracker.recordWebVital('LCP', 800);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(3);
      expect(metrics[0].type).toBe('api-call');
      expect(metrics[1].type).toBe('render');
      expect(metrics[2].type).toBe('web-vital');
    });

    it('evicts oldest metrics when max size is exceeded', () => {
      const tracker = new TestablePerformanceTracker({ maxMetrics: 3 });
      tracker.trackApiCall('/a', 'get', 10, 200);
      tracker.trackApiCall('/b', 'get', 20, 200);
      tracker.trackApiCall('/c', 'get', 30, 200);
      tracker.trackApiCall('/d', 'get', 40, 200);

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(3);
      // Oldest (/a) should have been evicted
      expect(metrics[0].name).toBe('GET /b');
      expect(metrics[2].name).toBe('GET /d');
    });

    it('includes timestamp on every metric', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/x', 'get', 5, 200);

      expect(tracker.getMetrics()[0].timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    });
  });

  // ── Page load tracking ───────────────────────────────────────────

  describe('Page load tracking', () => {
    it('records page load metric with meta', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.recordPageLoad(1500, { domContentLoaded: 800, domInteractive: 600 });

      const metrics = tracker.getMetrics();
      expect(metrics).toHaveLength(1);
      expect(metrics[0].type).toBe('page-load');
      expect(metrics[0].name).toBe('page-load');
      expect(metrics[0].value).toBe(1500);
      expect(metrics[0].meta).toEqual({ domContentLoaded: 800, domInteractive: 600 });
    });
  });

  // ── Console logging in debug mode ────────────────────────────────

  describe('Debug logging', () => {
    it('logs to console.debug when debug is enabled', () => {
      const tracker = new TestablePerformanceTracker({ debug: true });
      tracker.trackApiCall('/api/v1/batches', 'get', 100, 200);

      expect(debugSpy).toHaveBeenCalledOnce();
      expect(debugSpy.mock.calls[0][0]).toBe('[PerfTracker]');
      expect(debugSpy.mock.calls[0][1]).toBe('GET /api/v1/batches');
    });

    it('does not log to console.debug when debug is disabled', () => {
      const tracker = new TestablePerformanceTracker({ debug: false });
      tracker.trackApiCall('/api/v1/batches', 'get', 100, 200);

      expect(debugSpy).not.toHaveBeenCalled();
    });
  });

  // ── Batch sending when endpoint is configured ────────────────────

  describe('Batch sending to remote endpoint', () => {
    it('enqueues metrics when endpoint is configured', () => {
      const tracker = new TestablePerformanceTracker({ endpoint: 'https://perf.example.com/ingest' });
      tracker.trackApiCall('/api/v1/batches', 'get', 100, 200);
      tracker.trackRender('BatchList', 20);

      expect(tracker.pendingSend).toHaveLength(2);
    });

    it('does not enqueue metrics when no endpoint is configured', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/api/v1/batches', 'get', 100, 200);

      expect(tracker.pendingSend).toHaveLength(0);
    });

    it('sends batched metrics via fetch on flush', () => {
      const tracker = new TestablePerformanceTracker({ endpoint: 'https://perf.example.com/ingest' });
      tracker.trackApiCall('/a', 'get', 10, 200);
      tracker.trackRender('Comp', 5);

      tracker.flushToEndpoint();

      expect(fetchSpy).toHaveBeenCalledOnce();
      const [url, opts] = fetchSpy.mock.calls[0] as [string, RequestInit];
      expect(url).toBe('https://perf.example.com/ingest');
      expect(opts.method).toBe('POST');

      const body = JSON.parse(opts.body as string);
      expect(body.metrics).toHaveLength(2);
    });

    it('clears pending queue after flush', () => {
      const tracker = new TestablePerformanceTracker({ endpoint: 'https://perf.example.com/ingest' });
      tracker.trackApiCall('/a', 'get', 10, 200);
      tracker.flushToEndpoint();

      expect(tracker.pendingSend).toHaveLength(0);
    });

    it('flush is a no-op when pending queue is empty', () => {
      const tracker = new TestablePerformanceTracker({ endpoint: 'https://perf.example.com/ingest' });
      tracker.flushToEndpoint();

      expect(fetchSpy).not.toHaveBeenCalled();
    });

    it('flush is a no-op when no endpoint is configured', () => {
      const tracker = new TestablePerformanceTracker();
      tracker.trackApiCall('/a', 'get', 10, 200);
      tracker.flushToEndpoint();

      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });
});
