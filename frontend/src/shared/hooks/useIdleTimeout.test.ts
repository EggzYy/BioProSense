import { renderHook, act } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { useIdleTimeout } from './useIdleTimeout';

describe('useIdleTimeout', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('calls onTimeout after the specified timeout', () => {
    const onTimeout = vi.fn();
    renderHook(() =>
      useIdleTimeout({ onTimeout, timeoutMs: 5000, enabled: true }),
    );

    expect(onTimeout).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(5000);
    });

    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('calls onWarning before timeout', () => {
    const onTimeout = vi.fn();
    const onWarning = vi.fn();
    renderHook(() =>
      useIdleTimeout({
        onTimeout,
        onWarning,
        timeoutMs: 10_000,
        warningMs: 3000,
        enabled: true,
      }),
    );

    // Warning fires at 10000 - 3000 = 7000ms
    act(() => {
      vi.advanceTimersByTime(7000);
    });
    expect(onWarning).toHaveBeenCalledTimes(1);
    expect(onTimeout).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('resets the timer on user activity (after throttle window)', () => {
    const onTimeout = vi.fn();
    renderHook(() =>
      useIdleTimeout({ onTimeout, timeoutMs: 60_000, enabled: true }),
    );

    // Advance 31 seconds (past the 30s throttle window)
    act(() => {
      vi.advanceTimersByTime(31_000);
    });

    // Simulate activity — should reset the timer
    act(() => {
      document.dispatchEvent(new Event('mousemove'));
    });

    // Advance another 59 seconds — should NOT have timed out yet (timer was reset)
    act(() => {
      vi.advanceTimersByTime(59_000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Advance 1 more second to hit the full 60s from the reset
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('does not fire when disabled', () => {
    const onTimeout = vi.fn();
    renderHook(() =>
      useIdleTimeout({ onTimeout, timeoutMs: 1000, enabled: false }),
    );

    act(() => {
      vi.advanceTimersByTime(5000);
    });

    expect(onTimeout).not.toHaveBeenCalled();
  });

  it('cleans up event listeners on unmount', () => {
    const onTimeout = vi.fn();
    const removeSpy = vi.spyOn(document, 'removeEventListener');

    const { unmount } = renderHook(() =>
      useIdleTimeout({ onTimeout, timeoutMs: 60_000, enabled: true }),
    );

    unmount();

    const removedEvents = removeSpy.mock.calls.map((c) => c[0]);
    expect(removedEvents).toContain('mousemove');
    expect(removedEvents).toContain('keydown');
    expect(removedEvents).toContain('mousedown');
    expect(removedEvents).toContain('touchstart');
    expect(removedEvents).toContain('scroll');

    removeSpy.mockRestore();
  });

  it('resetTimer manually restarts the countdown', () => {
    const onTimeout = vi.fn();
    const { result } = renderHook(() =>
      useIdleTimeout({ onTimeout, timeoutMs: 5000, enabled: true }),
    );

    // Advance 4 seconds
    act(() => {
      vi.advanceTimersByTime(4000);
    });

    // Manually reset
    act(() => {
      result.current.resetTimer();
    });

    // Advance 4 more seconds — should NOT have fired (reset happened)
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Advance 1 more second to complete the 5s from reset
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });
});
