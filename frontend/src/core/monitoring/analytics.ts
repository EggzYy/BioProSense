/**
 * Lightweight user analytics service for tracking page views and events.
 *
 * - Tracks page views (path, referrer, timestamp)
 * - Tracks events (category, action, label, value) for button clicks and feature usage
 * - Stores events in memory with configurable max size (default 1000)
 * - Respects user opt-out preference stored in localStorage key `analytics_opt_out`
 * - Optionally sends events to a remote endpoint via VITE_ANALYTICS_ENDPOINT (batch every 15s)
 * - Logs events to console when VITE_DEBUG is 'true'
 *
 * Req 29.5, 29.6
 */

export type AnalyticsEventType = 'page_view' | 'event';

export interface AnalyticsEvent {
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
const DEFAULT_MAX_EVENTS = 1000;
const BATCH_SEND_INTERVAL_MS = 15_000;

class AnalyticsService {
  private events: AnalyticsEvent[] = [];
  private maxEvents: number;
  private pendingSend: AnalyticsEvent[] = [];
  private sendTimerId: ReturnType<typeof setInterval> | null = null;

  constructor(maxEvents = DEFAULT_MAX_EVENTS) {
    this.maxEvents = maxEvents;
    this.scheduleSend();
  }

  // ── Opt-out / Opt-in ───────────────────────────────────────────────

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
      // localStorage unavailable — silently ignore
    }
  }

  optIn(): void {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // localStorage unavailable — silently ignore
    }
  }

  // ── Tracking methods ───────────────────────────────────────────────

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

  // ── Retrieval ──────────────────────────────────────────────────────

  getEvents(): ReadonlyArray<AnalyticsEvent> {
    return this.events;
  }

  // ── Visible for testing — reset internal state ─────────────────────

  _reset(): void {
    this.events = [];
    this.pendingSend = [];
    if (this.sendTimerId) {
      clearInterval(this.sendTimerId);
      this.sendTimerId = null;
    }
  }

  // ── Internal helpers ───────────────────────────────────────────────

  private record(event: AnalyticsEvent): void {
    this.events.push(event);
    if (this.events.length > this.maxEvents) {
      this.events.shift();
    }

    this.debugLog(event);
    this.enqueueForSend(event);
  }

  private debugLog(event: AnalyticsEvent): void {
    try {
      if (import.meta.env.VITE_DEBUG === 'true') {
        console.debug('[Analytics]', event.type, event);
      }
    } catch {
      // import.meta.env may not exist in test environments
    }
  }

  private enqueueForSend(event: AnalyticsEvent): void {
    const endpoint = this.getEndpoint();
    if (!endpoint) return;

    this.pendingSend.push(event);
  }

  private scheduleSend(): void {
    const endpoint = this.getEndpoint();
    if (!endpoint) return;

    this.sendTimerId = setInterval(() => {
      this.flushToEndpoint();
    }, BATCH_SEND_INTERVAL_MS);
  }

  private flushToEndpoint(): void {
    const endpoint = this.getEndpoint();
    if (!endpoint || this.pendingSend.length === 0) return;

    const batch = this.pendingSend.splice(0);

    // Fire-and-forget
    fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ events: batch }),
    }).catch(() => {
      // Silently swallow — analytics failures should not cascade
    });
  }

  private getEndpoint(): string | undefined {
    try {
      return import.meta.env.VITE_ANALYTICS_ENDPOINT as string | undefined;
    } catch {
      return undefined;
    }
  }
}

/** Singleton instance used across the app. */
export const analytics = new AnalyticsService();
