/**
 * Lightweight performance tracking service using native Performance APIs.
 *
 * - Tracks Web Vitals (LCP, FID/INP, CLS) via PerformanceObserver
 * - Tracks page load time via navigation entries
 * - Provides methods for API call and component render tracking
 * - Stores metrics in memory with configurable max size
 * - Optionally logs to console (VITE_DEBUG) and sends to remote endpoint (VITE_PERF_ENDPOINT)
 *
 * Req 29.3, 29.4
 */

export type MetricType =
  | 'web-vital'
  | 'page-load'
  | 'api-call'
  | 'render';

export interface PerformanceMetric {
  type: MetricType;
  name: string;
  value: number;
  timestamp: string;
  meta?: Record<string, unknown>;
}

const DEFAULT_MAX_METRICS = 500;
const BATCH_SEND_INTERVAL_MS = 10_000;

class PerformanceTracker {
  private metrics: PerformanceMetric[] = [];
  private maxMetrics: number;
  private observers: PerformanceObserver[] = [];
  private sendTimerId: ReturnType<typeof setTimeout> | null = null;
  private pendingSend: PerformanceMetric[] = [];
  private initialized = false;

  constructor(maxMetrics = DEFAULT_MAX_METRICS) {
    this.maxMetrics = maxMetrics;
  }

  /**
   * Initialize observers for Web Vitals and page load metrics.
   * Safe to call in non-browser environments (no-ops gracefully).
   */
  init(): void {
    if (this.initialized) return;
    this.initialized = true;

    if (typeof PerformanceObserver === 'undefined') return;

    this.observeLCP();
    this.observeFID();
    this.observeCLS();
    this.trackPageLoad();
    this.scheduleSend();
  }

  // ── Public tracking methods ────────────────────────────────────────

  trackApiCall(
    url: string,
    method: string,
    durationMs: number,
    status: number,
  ): void {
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

  /** Visible for testing — reset internal state. */
  _reset(): void {
    this.metrics = [];
    this.pendingSend = [];
    this.observers.forEach((o) => o.disconnect());
    this.observers = [];
    if (this.sendTimerId) {
      clearTimeout(this.sendTimerId);
      this.sendTimerId = null;
    }
    this.initialized = false;
  }

  // ── Web Vitals observers ───────────────────────────────────────────

  private observeLCP(): void {
    try {
      const obs = new PerformanceObserver((list) => {
        const entries = list.getEntries();
        const last = entries[entries.length - 1];
        if (last) {
          this.record({
            type: 'web-vital',
            name: 'LCP',
            value: last.startTime,
            timestamp: new Date().toISOString(),
          });
        }
      });
      obs.observe({ type: 'largest-contentful-paint', buffered: true });
      this.observers.push(obs);
    } catch {
      // Entry type not supported in this browser — skip silently
    }
  }

  private observeFID(): void {
    try {
      const obs = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          this.record({
            type: 'web-vital',
            name: 'FID',
            value: (entry as PerformanceEventTiming).processingStart - entry.startTime,
            timestamp: new Date().toISOString(),
          });
        }
      });
      obs.observe({ type: 'first-input', buffered: true });
      this.observers.push(obs);
    } catch {
      // Entry type not supported — skip silently
    }
  }

  private observeCLS(): void {
    try {
      let clsValue = 0;
      const obs = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          const layoutShift = entry as PerformanceEntry & {
            hadRecentInput?: boolean;
            value?: number;
          };
          if (!layoutShift.hadRecentInput && layoutShift.value != null) {
            clsValue += layoutShift.value;
            this.record({
              type: 'web-vital',
              name: 'CLS',
              value: clsValue,
              timestamp: new Date().toISOString(),
            });
          }
        }
      });
      obs.observe({ type: 'layout-shift', buffered: true });
      this.observers.push(obs);
    } catch {
      // Entry type not supported — skip silently
    }
  }

  // ── Page load tracking ─────────────────────────────────────────────

  private trackPageLoad(): void {
    // Use a small delay so navigation timing entries are available
    setTimeout(() => {
      try {
        const entries = performance.getEntriesByType('navigation');
        if (entries.length > 0) {
          const nav = entries[0] as PerformanceNavigationTiming;
          this.record({
            type: 'page-load',
            name: 'page-load',
            value: nav.loadEventEnd - nav.startTime,
            timestamp: new Date().toISOString(),
            meta: {
              domContentLoaded: nav.domContentLoadedEventEnd - nav.startTime,
              domInteractive: nav.domInteractive - nav.startTime,
            },
          });
        }
      } catch {
        // Timing API not available — skip
      }
    }, 0);
  }

  // ── Internal helpers ───────────────────────────────────────────────

  private record(metric: PerformanceMetric): void {
    this.metrics.push(metric);
    if (this.metrics.length > this.maxMetrics) {
      this.metrics.shift();
    }

    this.debugLog(metric);
    this.enqueueForSend(metric);
  }

  private debugLog(metric: PerformanceMetric): void {
    try {
      if (import.meta.env.VITE_DEBUG === 'true') {
        console.debug('[PerfTracker]', metric.name, `${metric.value.toFixed(2)}ms`, metric);
      }
    } catch {
      // import.meta.env may not exist in test environments
    }
  }

  private enqueueForSend(metric: PerformanceMetric): void {
    const endpoint = this.getEndpoint();
    if (!endpoint) return;

    this.pendingSend.push(metric);
  }

  private scheduleSend(): void {
    const endpoint = this.getEndpoint();
    if (!endpoint) return;

    this.sendTimerId = setInterval(() => {
      this.flushToEndpoint();
    }, BATCH_SEND_INTERVAL_MS) as unknown as ReturnType<typeof setTimeout>;
  }

  private flushToEndpoint(): void {
    const endpoint = this.getEndpoint();
    if (!endpoint || this.pendingSend.length === 0) return;

    const batch = this.pendingSend.splice(0);

    // Fire-and-forget
    fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ metrics: batch }),
    }).catch(() => {
      // Silently swallow — logging failures should not cascade
    });
  }

  private getEndpoint(): string | undefined {
    try {
      return import.meta.env.VITE_PERF_ENDPOINT as string | undefined;
    } catch {
      return undefined;
    }
  }
}

/** Singleton instance used across the app. */
export const performanceTracker = new PerformanceTracker();
