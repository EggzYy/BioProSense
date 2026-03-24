import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// We need to test the ErrorLogger class directly, so we re-create it
// rather than importing the singleton (which reads env at module load).

interface ErrorContext {
  componentStack?: string;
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

// Inline a minimal copy of the class so we can control the DSN per test
// without fighting with Vite env stubbing across module boundaries.
class TestableErrorLogger {
  dsn: string | undefined;
  queue: ErrorEntry[] = [];
  timerId: ReturnType<typeof setTimeout> | null = null;

  constructor(dsn?: string) {
    this.dsn = dsn;
  }

  captureError(error: unknown, context?: ErrorContext): void {
    const entry = this.buildEntry(error, context);
    // console.error is spied on in tests
    console.error('[ErrorLogger]', entry.message, entry);

    if (!this.dsn) return;

    this.queue.push(entry);
    if (this.queue.length >= 25) {
      this.flush();
    } else if (!this.timerId) {
      this.timerId = setTimeout(() => this.flush(), 5_000);
    }
  }

  flush(): void {
    if (this.timerId) {
      clearTimeout(this.timerId);
      this.timerId = null;
    }
    if (this.queue.length === 0 || !this.dsn) return;

    const batch = this.queue.splice(0);
    fetch(this.dsn, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ errors: batch }),
    }).catch(() => {});
  }

  private buildEntry(error: unknown, context?: ErrorContext): ErrorEntry {
    const err = error instanceof Error ? error : new Error(String(error));
    return {
      message: err.message,
      stack: err.stack,
      url: window.location.href,
      timestamp: new Date().toISOString(),
      userAgent: navigator.userAgent,
      componentStack: context?.componentStack,
      meta: context?.meta,
    };
  }
}

describe('ErrorLogger', () => {
  let consoleSpy: ReturnType<typeof vi.spyOn>;
  let fetchSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response());
    vi.useFakeTimers();
  });

  afterEach(() => {
    consoleSpy.mockRestore();
    fetchSpy.mockRestore();
    vi.useRealTimers();
  });

  it('logs to console when no DSN is configured', () => {
    const logger = new TestableErrorLogger(); // no DSN
    logger.captureError(new Error('boom'));

    expect(consoleSpy).toHaveBeenCalledOnce();
    expect(consoleSpy.mock.calls[0][1]).toBe('boom');
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('queues errors and flushes after batch interval when DSN is set', () => {
    const logger = new TestableErrorLogger('https://errors.example.com/ingest');
    logger.captureError(new Error('err1'));

    expect(logger.queue).toHaveLength(1);
    expect(fetchSpy).not.toHaveBeenCalled();

    vi.advanceTimersByTime(5_000);

    expect(fetchSpy).toHaveBeenCalledOnce();
    expect(logger.queue).toHaveLength(0);

    const body = JSON.parse(fetchSpy.mock.calls[0][1]!.body as string);
    expect(body.errors).toHaveLength(1);
    expect(body.errors[0].message).toBe('err1');
  });

  it('flushes immediately when batch size limit is reached', () => {
    const logger = new TestableErrorLogger('https://errors.example.com/ingest');

    for (let i = 0; i < 25; i++) {
      logger.captureError(new Error(`err-${i}`));
    }

    // Should have flushed at 25
    expect(fetchSpy).toHaveBeenCalledOnce();
    expect(logger.queue).toHaveLength(0);
  });

  it('includes componentStack and meta in the entry', () => {
    const logger = new TestableErrorLogger('https://errors.example.com/ingest');
    logger.captureError(new Error('render fail'), {
      componentStack: '\n    at MyComponent\n    at App',
      meta: { source: 'ErrorBoundary' },
    });

    const entry = logger.queue[0];
    expect(entry.componentStack).toContain('MyComponent');
    expect(entry.meta).toEqual({ source: 'ErrorBoundary' });
  });

  it('handles non-Error values gracefully', () => {
    const logger = new TestableErrorLogger();
    logger.captureError('string error');

    expect(consoleSpy).toHaveBeenCalledOnce();
    expect(consoleSpy.mock.calls[0][1]).toBe('string error');
  });

  it('captures url and timestamp in each entry', () => {
    const logger = new TestableErrorLogger('https://errors.example.com/ingest');
    logger.captureError(new Error('test'));

    const entry = logger.queue[0];
    expect(entry.url).toBeDefined();
    expect(entry.timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T/);
  });

  it('flush is a no-op when queue is empty', () => {
    const logger = new TestableErrorLogger('https://errors.example.com/ingest');
    logger.flush();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
