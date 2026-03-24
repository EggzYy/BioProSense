import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// ---------------------------------------------------------------------------
// Testable copy of AnalyticsService (same pattern as performanceTracker.test.ts)
// so we can control env-like behaviour per test without Vite env stubbing.
// ---------------------------------------------------------------------------

type AnalyticsEventType = 'page_view' | 'event';

interface AnalyticsEvent {
  type: AnalyticsEventType;
  timestamp: string;
  path?: string;
  referrer?: string;
  category?: string;
  action?: string;
  label?: string;
  value?: number;
}

const STORAGE_KEY = 'analytics_opt_out';

class TestableAnalyticsService {
  events: AnalyticsEvent[] = [];
  maxEvents: number;
  pendingSend: AnalyticsEvent[] = [];
  debugEnabled: boolean;
  endpoint: string | undefined;

  constructor(opts: { maxEvents?: number; debug?: boolean; endpoint?: string } = {}) {
    this.maxEvents = opts.maxEvents ?? 1000;
    this.debugEnabled = opts.debug ?? false;
    this.endpoint = opts.endpoint;
  }

  isOptedOut(): boolean {
    try {
      return localStorage.getItem(STORAGE_KEY) === 'true';
    } catch {
      return false;
    }
  }

  optOut(): void {
    try {
      localStorage.setItem(STORAGE_KEY, 'true');
    } catch {
      // ignore
    }
  }

  optIn(): void {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
  }

  trackPageView(path: string): void {
    if (this.isOptedOut()) return;

    const event: AnalyticsEvent = {
      type: 'page_view',
      timestamp: new Date().toISOString(),
      path,
      referrer: typeof document !== 'undefined' ? document.referrer : '',
    };

    this.record(event);
  }

  trackEvent(category: string, action: string, label?: string, value?: number): void {
    if (this.isOptedOut()) return;

    const event: AnalyticsEvent = {
      type: 'event',
      timestamp: new Date().toISOString(),
      category,
      action,
      label,
      value,
    };

    this.record(event);
  }

  getEvents(): ReadonlyArray<AnalyticsEvent> {
    return this.events;
  }

  flushToEndpoint(): void {
    if (!this.endpoint || this.pendingSend.length === 0) return;
    const batch = this.pendingSend.splice(0);
    fetch(this.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ events: batch }),
    }).catch(() => {});
  }

  private record(event: AnalyticsEvent): void {
    this.events.push(event);
    if (this.events.length > this.maxEvents) {
      this.events.shift();
    }
    if (this.debugEnabled) {
      console.debug('[Analytics]', event.type, event);
    }
    if (this.endpoint) {
      this.pendingSend.push(event);
    }
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('AnalyticsService', () => {
  let debugSpy: ReturnType<typeof vi.spyOn>;
  let fetchSpy: ReturnType<typeof vi.spyOn> & { mock: { calls: unknown[][] } };

  beforeEach(() => {
    localStorage.clear();
    debugSpy = vi.spyOn(console, 'debug').mockImplementation(() => {});
    fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response()) as typeof fetchSpy;
  });

  afterEach(() => {
    debugSpy.mockRestore();
    fetchSpy.mockRestore();
  });

  // ── Page view tracking ───────────────────────────────────────────

  describe('Page view tracking', () => {
    it('records a page view with path and timestamp', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/bioprocess/batches');

      const events = svc.getEvents();
      expect(events).toHaveLength(1);
      expect(events[0].type).toBe('page_view');
      expect(events[0].path).toBe('/bioprocess/batches');
      expect(events[0].timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    });

    it('records referrer on page view', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/login');

      // In jsdom, document.referrer is '' by default
      expect(svc.getEvents()[0].referrer).toBeDefined();
    });

    it('records multiple page views in order', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/login');
      svc.trackPageView('/bioprocess');
      svc.trackPageView('/bioprocess/batches');

      const events = svc.getEvents();
      expect(events).toHaveLength(3);
      expect(events[0].path).toBe('/login');
      expect(events[2].path).toBe('/bioprocess/batches');
    });
  });

  // ── Event tracking ───────────────────────────────────────────────

  describe('Event tracking', () => {
    it('records an event with category and action', () => {
      const svc = new TestableAnalyticsService();
      svc.trackEvent('button', 'click');

      const events = svc.getEvents();
      expect(events).toHaveLength(1);
      expect(events[0].type).toBe('event');
      expect(events[0].category).toBe('button');
      expect(events[0].action).toBe('click');
    });

    it('records optional label and value', () => {
      const svc = new TestableAnalyticsService();
      svc.trackEvent('feature', 'use', 'synthetic-data', 5);

      const e = svc.getEvents()[0];
      expect(e.label).toBe('synthetic-data');
      expect(e.value).toBe(5);
    });

    it('records event without optional fields', () => {
      const svc = new TestableAnalyticsService();
      svc.trackEvent('navigation', 'sidebar-click');

      const e = svc.getEvents()[0];
      expect(e.label).toBeUndefined();
      expect(e.value).toBeUndefined();
    });
  });

  // ── Opt-out prevents recording ───────────────────────────────────

  describe('Opt-out prevents recording', () => {
    it('does not record page views when opted out', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();
      svc.trackPageView('/bioprocess');

      expect(svc.getEvents()).toHaveLength(0);
    });

    it('does not record events when opted out', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();
      svc.trackEvent('button', 'click');

      expect(svc.getEvents()).toHaveLength(0);
    });

    it('persists opt-out preference in localStorage', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();

      expect(localStorage.getItem(STORAGE_KEY)).toBe('true');
    });

    it('isOptedOut returns true after optOut', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();

      expect(svc.isOptedOut()).toBe(true);
    });
  });

  // ── Opt-in resumes recording ─────────────────────────────────────

  describe('Opt-in resumes recording', () => {
    it('resumes recording after opt-in', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();
      svc.trackPageView('/a');
      expect(svc.getEvents()).toHaveLength(0);

      svc.optIn();
      svc.trackPageView('/b');
      expect(svc.getEvents()).toHaveLength(1);
      expect(svc.getEvents()[0].path).toBe('/b');
    });

    it('removes opt-out key from localStorage', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();
      svc.optIn();

      expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    });

    it('isOptedOut returns false after opt-in', () => {
      const svc = new TestableAnalyticsService();
      svc.optOut();
      svc.optIn();

      expect(svc.isOptedOut()).toBe(false);
    });
  });

  // ── Events retrieval ─────────────────────────────────────────────

  describe('Events retrieval', () => {
    it('returns empty array when no events recorded', () => {
      const svc = new TestableAnalyticsService();
      expect(svc.getEvents()).toEqual([]);
    });

    it('returns all recorded events in order', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/a');
      svc.trackEvent('btn', 'click');
      svc.trackPageView('/b');

      const events = svc.getEvents();
      expect(events).toHaveLength(3);
      expect(events[0].type).toBe('page_view');
      expect(events[1].type).toBe('event');
      expect(events[2].type).toBe('page_view');
    });

    it('includes timestamp on every event', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/x');
      svc.trackEvent('cat', 'act');

      for (const e of svc.getEvents()) {
        expect(e.timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T/);
      }
    });
  });

  // ── Max size eviction ────────────────────────────────────────────

  describe('Max size eviction', () => {
    it('evicts oldest events when max size is exceeded', () => {
      const svc = new TestableAnalyticsService({ maxEvents: 3 });
      svc.trackPageView('/a');
      svc.trackPageView('/b');
      svc.trackPageView('/c');
      svc.trackPageView('/d');

      const events = svc.getEvents();
      expect(events).toHaveLength(3);
      expect(events[0].path).toBe('/b');
      expect(events[2].path).toBe('/d');
    });

    it('maintains correct count after many evictions', () => {
      const svc = new TestableAnalyticsService({ maxEvents: 2 });
      for (let i = 0; i < 10; i++) {
        svc.trackPageView(`/page-${i}`);
      }

      const events = svc.getEvents();
      expect(events).toHaveLength(2);
      expect(events[0].path).toBe('/page-8');
      expect(events[1].path).toBe('/page-9');
    });
  });

  // ── Console logging in debug mode ────────────────────────────────

  describe('Debug logging', () => {
    it('logs to console.debug when debug is enabled', () => {
      const svc = new TestableAnalyticsService({ debug: true });
      svc.trackPageView('/bioprocess');

      expect(debugSpy).toHaveBeenCalledOnce();
      expect(debugSpy.mock.calls[0][0]).toBe('[Analytics]');
      expect(debugSpy.mock.calls[0][1]).toBe('page_view');
    });

    it('logs events to console.debug when debug is enabled', () => {
      const svc = new TestableAnalyticsService({ debug: true });
      svc.trackEvent('button', 'click');

      expect(debugSpy).toHaveBeenCalledOnce();
      expect(debugSpy.mock.calls[0][1]).toBe('event');
    });

    it('does not log when debug is disabled', () => {
      const svc = new TestableAnalyticsService({ debug: false });
      svc.trackPageView('/bioprocess');
      svc.trackEvent('button', 'click');

      expect(debugSpy).not.toHaveBeenCalled();
    });
  });

  // ── Batch sending when endpoint is configured ────────────────────

  describe('Batch sending to remote endpoint', () => {
    it('enqueues events when endpoint is configured', () => {
      const svc = new TestableAnalyticsService({ endpoint: 'https://analytics.example.com/ingest' });
      svc.trackPageView('/a');
      svc.trackEvent('btn', 'click');

      expect(svc.pendingSend).toHaveLength(2);
    });

    it('does not enqueue events when no endpoint is configured', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/a');

      expect(svc.pendingSend).toHaveLength(0);
    });

    it('sends batched events via fetch on flush', () => {
      const svc = new TestableAnalyticsService({ endpoint: 'https://analytics.example.com/ingest' });
      svc.trackPageView('/a');
      svc.trackEvent('btn', 'click');

      svc.flushToEndpoint();

      expect(fetchSpy).toHaveBeenCalledOnce();
      const [url, opts] = fetchSpy.mock.calls[0] as [string, RequestInit];
      expect(url).toBe('https://analytics.example.com/ingest');
      expect(opts.method).toBe('POST');

      const body = JSON.parse(opts.body as string);
      expect(body.events).toHaveLength(2);
    });

    it('clears pending queue after flush', () => {
      const svc = new TestableAnalyticsService({ endpoint: 'https://analytics.example.com/ingest' });
      svc.trackPageView('/a');
      svc.flushToEndpoint();

      expect(svc.pendingSend).toHaveLength(0);
    });

    it('flush is a no-op when pending queue is empty', () => {
      const svc = new TestableAnalyticsService({ endpoint: 'https://analytics.example.com/ingest' });
      svc.flushToEndpoint();

      expect(fetchSpy).not.toHaveBeenCalled();
    });

    it('flush is a no-op when no endpoint is configured', () => {
      const svc = new TestableAnalyticsService();
      svc.trackPageView('/a');
      svc.flushToEndpoint();

      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });
});
