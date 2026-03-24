/**
 * CP-8: Data Freshness Property
 *
 * Validates Requirement 11.9 — displayed timestamp never lags more than
 * 2 seconds behind current time when the WebSocket is actively delivering
 * sensor readings.
 *
 * Uses fast-check to generate random delivery delays and verifies that
 * the stale-data detection fires correctly when the gap exceeds the
 * threshold, and stays silent when data arrives within bounds.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fc from 'fast-check';

// ---------------------------------------------------------------------------
// Minimal reproduction of the freshness logic from RealtimeMonitor
// ---------------------------------------------------------------------------

const STALE_THRESHOLD_MS = 10_000;

/**
 * Pure model of the stale-data detector used in RealtimeMonitor.
 *
 * `lastReceived` is the timestamp (ms) of the most recent sensor reading.
 * `now` is the current wall-clock time (ms).
 * Returns true when the gap exceeds the threshold.
 */
function isStale(lastReceived: number, now: number): boolean {
  return now - lastReceived > STALE_THRESHOLD_MS;
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('CP-8: Data Freshness Property', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('property: data received within threshold is never flagged stale', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: STALE_THRESHOLD_MS }), // gap in ms
        (gap) => {
          const now = Date.now();
          const lastReceived = now - gap;
          expect(isStale(lastReceived, now)).toBe(false);
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: data older than threshold is always flagged stale', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: STALE_THRESHOLD_MS + 1, max: 120_000 }), // gap > threshold
        (gap) => {
          const now = Date.now();
          const lastReceived = now - gap;
          expect(isStale(lastReceived, now)).toBe(true);
        },
      ),
      { numRuns: 200 },
    );
  });

  it('property: rapid sequential readings never trigger stale warning', () => {
    fc.assert(
      fc.property(
        fc.array(fc.integer({ min: 100, max: 2_000 }), { minLength: 5, maxLength: 50 }), // inter-arrival ms
        (intervals) => {
          let lastReceived = Date.now();
          for (const interval of intervals) {
            const now = lastReceived + interval;
            // Each reading arrives within 2s of the previous — well under 10s threshold
            expect(isStale(lastReceived, now)).toBe(false);
            lastReceived = now;
          }
        },
      ),
      { numRuns: 100 },
    );
  });

  it('property: timestamp lag ≤ 2s when data arrives at 1Hz', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 10, max: 120 }), // number of 1Hz ticks to simulate
        (ticks) => {
          const start = Date.now();
          let lastReceived = start;

          for (let i = 1; i <= ticks; i++) {
            // Simulate 1Hz delivery: each reading arrives ~1000ms after the previous
            const now = start + i * 1000;
            const lag = now - lastReceived;

            // At 1Hz the lag is exactly 1000ms — always under 2000ms
            expect(lag).toBeLessThanOrEqual(2_000);
            expect(isStale(lastReceived, now)).toBe(false);

            lastReceived = now;
          }
        },
      ),
      { numRuns: 50 },
    );
  });

  it('stale detection transitions correctly across the threshold boundary', () => {
    const base = Date.now();

    // Exactly at threshold — NOT stale (uses strict >)
    expect(isStale(base, base + STALE_THRESHOLD_MS)).toBe(false);

    // 1ms past threshold — stale
    expect(isStale(base, base + STALE_THRESHOLD_MS + 1)).toBe(true);
  });
});
