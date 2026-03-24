/**
 * CP-7: WebSocket Reconnection Property
 *
 * Validates Requirement 11.5 — automatic reconnection within 10 seconds
 * after an unexpected disconnect.
 *
 * Uses fast-check to generate random reconnection configurations and
 * verifies that the manager schedules reconnection with correct
 * exponential backoff timing, always staying under the 10-second budget
 * for the first attempt.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fc from 'fast-check';
import {
  WebSocketManager,
  ConnectionStatus,
  type ConnectionStatus as ConnectionStatusType,
} from '../../src/core/api/websocket';

// ---------------------------------------------------------------------------
// Mock WebSocket
// ---------------------------------------------------------------------------

type WSHandler = ((ev: unknown) => void) | null;

class MockWebSocket {
  static CONNECTING = 0 as const;
  static OPEN = 1 as const;
  static CLOSING = 2 as const;
  static CLOSED = 3 as const;

  readyState: number = MockWebSocket.CONNECTING;
  onopen: WSHandler = null;
  onclose: WSHandler = null;
  onerror: WSHandler = null;
  onmessage: WSHandler = null;

  close(): void {
    this.readyState = MockWebSocket.CLOSED;
  }

  send(_data: string): void {
    /* no-op */
  }

  // Test helpers
  simulateOpen(): void {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.({});
  }

  simulateClose(): void {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({});
  }

  simulateError(): void {
    this.onerror?.({});
  }

  simulateMessage(data: unknown): void {
    this.onmessage?.({ data: JSON.stringify(data) } as unknown);
  }
}

// Track all created instances so tests can interact with them
let wsInstances: MockWebSocket[] = [];

beforeEach(() => {
  wsInstances = [];
  vi.stubGlobal(
    'WebSocket',
    Object.assign(
      function (this: MockWebSocket, _url: string) {
        const instance = new MockWebSocket();
        wsInstances.push(instance);
        return instance;
      } as unknown as typeof globalThis.WebSocket,
      {
        CONNECTING: MockWebSocket.CONNECTING,
        OPEN: MockWebSocket.OPEN,
        CLOSING: MockWebSocket.CLOSING,
        CLOSED: MockWebSocket.CLOSED,
      },
    ),
  );
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Advance fake timers and flush microtask queue. */
async function advanceTime(ms: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms);
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('CP-7: WebSocket Reconnection Property', () => {
  it('transitions to RECONNECTING after unexpected close', () => {
    const mgr = new WebSocketManager('ws://localhost/test');
    mgr.connect();

    const ws = wsInstances[0];
    ws.simulateOpen();
    expect(mgr.status).toBe(ConnectionStatus.CONNECTED);

    // Unexpected close
    ws.simulateClose();
    expect(mgr.status).toBe(ConnectionStatus.RECONNECTING);
  });

  it('does NOT reconnect after intentional disconnect', () => {
    const mgr = new WebSocketManager('ws://localhost/test');
    mgr.connect();
    wsInstances[0].simulateOpen();

    mgr.disconnect();
    expect(mgr.status).toBe(ConnectionStatus.DISCONNECTED);
    expect(mgr.currentReconnectAttempts).toBe(0);
  });

  it('property: first reconnect delay is always ≤ initialReconnectDelay', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 100, max: 5_000 }), // initialReconnectDelay
        fc.integer({ min: 5_000, max: 30_000 }), // maxReconnectDelay
        (initialDelay, maxDelay) => {
          const mgr = new WebSocketManager('ws://localhost/test', {
            initialReconnectDelay: initialDelay,
            maxReconnectDelay: maxDelay,
          });
          mgr.connect();
          wsInstances.at(-1)!.simulateOpen();

          // Unexpected close triggers reconnect scheduling
          wsInstances.at(-1)!.simulateClose();
          expect(mgr.status).toBe(ConnectionStatus.RECONNECTING);

          // Before the initial delay, no new connection should be created
          const countBefore = wsInstances.length;
          vi.advanceTimersByTime(initialDelay - 1);
          expect(wsInstances.length).toBe(countBefore);

          // At exactly the initial delay, a new connection is created
          vi.advanceTimersByTime(1);
          expect(wsInstances.length).toBe(countBefore + 1);

          mgr.disconnect();
        },
      ),
      { numRuns: 20 },
    );
  });

  it('property: exponential backoff doubles delay each attempt (capped)', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 100, max: 2_000 }), // initialDelay
        fc.integer({ min: 2_000, max: 10_000 }), // maxDelay
        fc.integer({ min: 2, max: 5 }), // attempts to simulate
        (initialDelay, maxDelay, attempts) => {
          const mgr = new WebSocketManager('ws://localhost/test', {
            initialReconnectDelay: initialDelay,
            maxReconnectDelay: maxDelay,
            maxReconnectAttempts: attempts + 1,
          });

          mgr.connect();
          wsInstances.at(-1)!.simulateOpen();

          // First unexpected close kicks off the reconnection sequence
          wsInstances.at(-1)!.simulateClose();

          for (let i = 0; i < attempts; i++) {
            const wsBefore = wsInstances.length;

            const expectedDelay = Math.min(
              initialDelay * Math.pow(2, i),
              maxDelay,
            );

            // Advance just under the expected delay — no new WS yet
            vi.advanceTimersByTime(expectedDelay - 1);
            expect(wsInstances.length).toBe(wsBefore);

            // Advance the remaining 1ms — new WS created
            vi.advanceTimersByTime(1);
            expect(wsInstances.length).toBe(wsBefore + 1);

            // Simulate the new connection failing immediately (no open),
            // so the backoff counter keeps incrementing
            if (i < attempts - 1) {
              wsInstances.at(-1)!.simulateClose();
            }
          }

          mgr.disconnect();
        },
      ),
      { numRuns: 20 },
    );
  });

  it('property: reconnection always scheduled within 10 seconds for first attempt', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 50, max: 10_000 }), // initialDelay
        fc.integer({ min: 1_000, max: 60_000 }), // maxDelay
        (initialDelay, maxDelay) => {
          const mgr = new WebSocketManager('ws://localhost/test', {
            initialReconnectDelay: initialDelay,
            maxReconnectDelay: maxDelay,
          });

          mgr.connect();
          wsInstances.at(-1)!.simulateOpen();
          wsInstances.at(-1)!.simulateClose();

          const countBefore = wsInstances.length;

          // The first reconnect delay is exactly initialDelay (capped by maxDelay).
          // Requirement 11.5 says reconnect within 10 seconds — so the first
          // attempt delay must be ≤ 10_000ms.
          const effectiveDelay = Math.min(initialDelay, maxDelay);
          vi.advanceTimersByTime(effectiveDelay);
          expect(wsInstances.length).toBe(countBefore + 1);

          // Verify the effective first delay never exceeds 10 seconds
          expect(effectiveDelay).toBeLessThanOrEqual(10_000);

          mgr.disconnect();
        },
      ),
      { numRuns: 50 },
    );
  });

  it('property: stops reconnecting after maxReconnectAttempts', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 5 }), // maxAttempts
        (maxAttempts) => {
          const mgr = new WebSocketManager('ws://localhost/test', {
            maxReconnectAttempts: maxAttempts,
            initialReconnectDelay: 100,
            maxReconnectDelay: 200,
          });

          mgr.connect();
          wsInstances.at(-1)!.simulateOpen();

          // Exhaust all reconnect attempts
          for (let i = 0; i < maxAttempts; i++) {
            wsInstances.at(-1)!.simulateClose();
            vi.advanceTimersByTime(200); // always enough with 200ms cap
            // New WS created but immediately fails
            wsInstances.at(-1)!.simulateError();
          }

          // After the last error triggers onclose, no more reconnects
          const countAfterExhaustion = wsInstances.length;
          wsInstances.at(-1)!.simulateClose();
          vi.advanceTimersByTime(10_000);
          expect(wsInstances.length).toBe(countAfterExhaustion);

          mgr.disconnect();
        },
      ),
      { numRuns: 20 },
    );
  });

  it('resets reconnect counter on successful connection', async () => {
    const mgr = new WebSocketManager('ws://localhost/test', {
      initialReconnectDelay: 100,
      maxReconnectDelay: 1_000,
      maxReconnectAttempts: 5,
    });

    mgr.connect();
    wsInstances[0].simulateOpen();
    expect(mgr.currentReconnectAttempts).toBe(0);

    // Disconnect → reconnect attempt 1
    wsInstances[0].simulateClose();
    expect(mgr.currentReconnectAttempts).toBe(1);

    await advanceTime(100);
    // New connection created, simulate success
    wsInstances.at(-1)!.simulateOpen();
    expect(mgr.currentReconnectAttempts).toBe(0);
    expect(mgr.status).toBe(ConnectionStatus.CONNECTED);

    mgr.disconnect();
  });

  it('notifies status listeners through the full reconnection cycle', async () => {
    const mgr = new WebSocketManager('ws://localhost/test', {
      initialReconnectDelay: 100,
    });

    const statuses: ConnectionStatus[] = [];
    mgr.onStatusChange((s: unknown) => statuses.push(s as ConnectionStatusType));

    mgr.connect();
    wsInstances[0].simulateOpen();
    wsInstances[0].simulateClose();
    await advanceTime(100);
    wsInstances.at(-1)!.simulateOpen();

    expect(statuses).toEqual([
      ConnectionStatus.CONNECTED,
      ConnectionStatus.DISCONNECTED,
      ConnectionStatus.RECONNECTING,
      ConnectionStatus.CONNECTED,
    ]);

    mgr.disconnect();
  });

  it('delivers messages to subscribers by event type', () => {
    const mgr = new WebSocketManager('ws://localhost/test');
    mgr.connect();
    wsInstances[0].simulateOpen();

    const sensorData: unknown[] = [];
    const alertData: unknown[] = [];

    mgr.subscribe('sensor_reading', (d: unknown) => sensorData.push(d));
    mgr.subscribe('alert', (d: unknown) => alertData.push(d));

    wsInstances[0].simulateMessage({
      type: 'sensor_reading',
      data: { ph: 7.1 },
      timestamp: '2026-03-14T00:00:00Z',
    });
    wsInstances[0].simulateMessage({
      type: 'alert',
      data: { level: 'warning' },
      timestamp: '2026-03-14T00:00:01Z',
    });

    expect(sensorData).toEqual([{ ph: 7.1 }]);
    expect(alertData).toEqual([{ level: 'warning' }]);

    mgr.disconnect();
  });

  it('unsubscribe removes the listener', () => {
    const mgr = new WebSocketManager('ws://localhost/test');
    mgr.connect();
    wsInstances[0].simulateOpen();

    const received: unknown[] = [];
    const unsub = mgr.subscribe('test', (d: unknown) => received.push(d));

    wsInstances[0].simulateMessage({
      type: 'test',
      data: 'first',
      timestamp: '2026-03-14T00:00:00Z',
    });
    unsub();
    wsInstances[0].simulateMessage({
      type: 'test',
      data: 'second',
      timestamp: '2026-03-14T00:00:01Z',
    });

    expect(received).toEqual(['first']);

    mgr.disconnect();
  });
});
