/**
 * Lightweight error logging service for client-side error capture.
 *
 * - Sends errors to a remote endpoint when VITE_ERROR_LOGGING_DSN is configured
 * - Falls back to console logging when no DSN is set
 * - Batches errors to avoid flooding the endpoint
 * - Captures rich context: component stack, URL, timestamp, user info
 *
 * Req 29.1, 29.2
 */

export interface ErrorContext {
  /** React component stack (from ErrorBoundary componentDidCatch) */
  componentStack?: string;
  /** Arbitrary key-value metadata */
  meta?: Record<string, unknown>;
}

interface ErrorEntry {
  message: string;
  stack?: string;
  url: string;
  timestamp: string;
  userAgent: string;
  componentStack?: string;
  meta?: Record<string, unknown>;
}

const BATCH_INTERVAL_MS = 5_000;
const MAX_BATCH_SIZE = 25;

class ErrorLogger {
  private dsn: string | undefined;
  private queue: ErrorEntry[] = [];
  private timerId: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    this.dsn = import.meta.env.VITE_ERROR_LOGGING_DSN as string | undefined;
  }

  /**
   * Capture an error with optional context and queue it for delivery.
   */
  captureError(error: unknown, context?: ErrorContext): void {
    const entry = this.buildEntry(error, context);

    // Always log to console so devtools stay useful
    console.error('[ErrorLogger]', entry.message, entry);

    if (!this.dsn) {
      return; // no remote endpoint configured — console-only
    }

    this.queue.push(entry);

    if (this.queue.length >= MAX_BATCH_SIZE) {
      this.flush();
    } else if (!this.timerId) {
      this.timerId = setTimeout(() => this.flush(), BATCH_INTERVAL_MS);
    }
  }

  /**
   * Immediately send all queued errors to the remote endpoint.
   */
  flush(): void {
    if (this.timerId) {
      clearTimeout(this.timerId);
      this.timerId = null;
    }

    if (this.queue.length === 0 || !this.dsn) {
      return;
    }

    const batch = this.queue.splice(0);

    // Fire-and-forget — we don't want logging failures to cascade
    fetch(this.dsn, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ errors: batch }),
    }).catch(() => {
      // Silently swallow — nothing useful we can do here
    });
  }

  // ── internals ──────────────────────────────────────────────────────

  private buildEntry(error: unknown, context?: ErrorContext): ErrorEntry {
    const err = error instanceof Error ? error : new Error(String(error));

    return {
      message: err.message,
      stack: err.stack,
      url: typeof window !== 'undefined' ? window.location.href : '',
      timestamp: new Date().toISOString(),
      userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
      componentStack: context?.componentStack,
      meta: context?.meta,
    };
  }
}

/** Singleton instance used across the app. */
export const errorLogger = new ErrorLogger();
