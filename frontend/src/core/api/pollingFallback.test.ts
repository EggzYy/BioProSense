/**
 * Tests for PollingFallback — HTTP polling fallback for WebSocket.
 *
 * Validates: Requirements 28.6
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { PollingFallback, type PollingFallbackOptions } from './pollingFallback';

// ---------------------------------------------------------------------------
// Mock apiClient
// ---------------------------------------------------------------------------

const mockGet = vi.fn();

vi.mock('@/core/api/client', () => ({
  default: { get: (...args: unknown[]) => mockGet(...args) },
}));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function createPoller(overrides: Partial<PollingFallbackOptions> = {}) {
  const onData = vi.fn();
  const onStatusChange = vi.fn();
  const poller = new PollingFallback({
    url: '/api/v1/ws/poll',
    interval: 1000,
    onData,
    onStatusChange,
    ...overrides,
  });
  return { poller, onData, onStatusChange };
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('PollingFallback', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mockGet.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('starts and stops correctly', () => {
    const { poller } = createPoller();

    expect(poller.isActive).toBe(false);
    poller.start();
    expect(poller.isActive).toBe(true);
    poller.stop();
    expect(poller.isActive).toBe(false);
  });

  it('start is idempotent', () => {
    const { poller } = createPoller();
    mockGet.mockResolvedValue({ data: { type: 'test', data: 1 } });

    poller.start();
    poller.start(); // second call should be no-op
    expect(poller.isActive).toBe(true);
    poller.stop();
  });

  it('calls onData on successful poll', async () => {
    const payload = { type: 'sensor', data: { ph: 7.1 } };
    mockGet.mockResolvedValue({ data: payload });

    const { poller, onData } = createPoller();
    poller.start();

    // First poll fires immediately (delay=0)
    await vi.advanceTimersByTimeAsync(0);

    expect(mockGet).toHaveBeenCalledWith('/api/v1/ws/poll');
    expect(onData).toHaveBeenCalledWith(payload);

    poller.stop();
  });

  it('reports connected status after successful poll', async () => {
    mockGet.mockResolvedValue({ data: {} });

    const { poller, onStatusChange } = createPoller();
    poller.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(onStatusChange).toHaveBeenCalledWith('connected');
    poller.stop();
  });

  it('reports error status on failed poll', async () => {
    mockGet.mockRejectedValue(new Error('Network error'));

    const { poller, onStatusChange } = createPoller();
    poller.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(onStatusChange).toHaveBeenCalledWith('error');
    poller.stop();
  });

  it('reports disconnected status when stopped', () => {
    const { poller, onStatusChange } = createPoller();
    poller.start();
    poller.stop();

    expect(onStatusChange).toHaveBeenCalledWith('disconnected');
  });

  it('polls at the configured interval after success', async () => {
    mockGet.mockResolvedValue({ data: { ok: true } });

    const { poller, onData } = createPoller({ interval: 500 });
    poller.start();

    // First poll (immediate)
    await vi.advanceTimersByTimeAsync(0);
    expect(onData).toHaveBeenCalledTimes(1);

    // Second poll after 500ms interval
    await vi.advanceTimersByTimeAsync(500);
    expect(onData).toHaveBeenCalledTimes(2);

    poller.stop();
  });

  it('applies exponential backoff on consecutive errors', async () => {
    mockGet.mockRejectedValue(new Error('fail'));

    const { poller, onStatusChange } = createPoller({ interval: 500 });
    poller.start();

    // First poll (immediate) — fails, consecutiveErrors=1 → backoff = 1000ms
    await vi.advanceTimersByTimeAsync(0);
    expect(onStatusChange).toHaveBeenCalledWith('error');

    // Should NOT poll again at 500ms (normal interval)
    mockGet.mockClear();
    await vi.advanceTimersByTimeAsync(500);
    expect(mockGet).not.toHaveBeenCalled();

    // Should poll at 1000ms (backoff for first error)
    await vi.advanceTimersByTimeAsync(500);
    expect(mockGet).toHaveBeenCalledTimes(1);

    poller.stop();
  });

  it('resets backoff after a successful poll', async () => {
    // First poll fails
    mockGet.mockRejectedValueOnce(new Error('fail'));
    // Second poll succeeds
    mockGet.mockResolvedValue({ data: { ok: true } });

    const { poller, onData } = createPoller({ interval: 500 });
    poller.start();

    // First poll (immediate) — fails
    await vi.advanceTimersByTimeAsync(0);
    expect(onData).not.toHaveBeenCalled();

    // Second poll after backoff (1000ms) — succeeds
    await vi.advanceTimersByTimeAsync(1000);
    expect(onData).toHaveBeenCalledTimes(1);

    // Third poll should use normal interval (500ms), not backoff
    mockGet.mockClear();
    onData.mockClear();
    await vi.advanceTimersByTimeAsync(500);
    expect(mockGet).toHaveBeenCalledTimes(1);

    poller.stop();
  });

  it('does not poll after stop', async () => {
    mockGet.mockResolvedValue({ data: {} });

    const { poller } = createPoller({ interval: 500 });
    poller.start();
    await vi.advanceTimersByTimeAsync(0);

    poller.stop();
    mockGet.mockClear();

    await vi.advanceTimersByTimeAsync(5000);
    expect(mockGet).not.toHaveBeenCalled();
  });
});
