/**
 * useIdleTimeout — tracks user inactivity and fires a callback after a timeout.
 *
 * Listens to mousemove, mousedown, keydown, touchstart, scroll events.
 * Throttles event handling via a timestamp check (every 30 seconds) to avoid
 * performance overhead.
 *
 * Requirements: 26.10
 */

import { useEffect, useRef, useCallback } from 'react';

const ACTIVITY_EVENTS: (keyof DocumentEventMap)[] = [
  'mousemove',
  'mousedown',
  'keydown',
  'touchstart',
  'scroll',
];

/** Minimum interval (ms) between timer resets to avoid excessive work. */
const THROTTLE_MS = 30_000;

export interface UseIdleTimeoutOptions {
  /** Timeout in milliseconds before the callback fires. Default: 30 minutes. */
  timeoutMs?: number;
  /** Called when the timeout expires. */
  onTimeout: () => void;
  /** Called when the warning period begins (timeoutMs - warningMs). */
  onWarning?: () => void;
  /** How many ms before timeout to trigger the warning. Default: 2 minutes. */
  warningMs?: number;
  /** Whether the hook is active. Default: true. */
  enabled?: boolean;
}

const THIRTY_MINUTES = 30 * 60 * 1000;
const TWO_MINUTES = 2 * 60 * 1000;

export function useIdleTimeout({
  timeoutMs = THIRTY_MINUTES,
  onTimeout,
  onWarning,
  warningMs = TWO_MINUTES,
  enabled = true,
}: UseIdleTimeoutOptions): { resetTimer: () => void } {
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const warningRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastActivityRef = useRef<number>(0);
  const onTimeoutRef = useRef(onTimeout);
  const onWarningRef = useRef(onWarning);

  // Keep callback refs current without re-running effects
  useEffect(() => {
    onTimeoutRef.current = onTimeout;
    onWarningRef.current = onWarning;
  });

  const clearTimers = useCallback(() => {
    if (timeoutRef.current !== null) {
      clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
    if (warningRef.current !== null) {
      clearTimeout(warningRef.current);
      warningRef.current = null;
    }
  }, []);

  const startTimers = useCallback(() => {
    clearTimers();

    // Warning timer (fires warningMs before timeout)
    const warningDelay = timeoutMs - warningMs;
    if (warningDelay > 0 && onWarningRef.current) {
      warningRef.current = setTimeout(() => {
        onWarningRef.current?.();
      }, warningDelay);
    }

    // Logout timer
    timeoutRef.current = setTimeout(() => {
      onTimeoutRef.current();
    }, timeoutMs);
  }, [timeoutMs, warningMs, clearTimers]);

  const resetTimer = useCallback(() => {
    lastActivityRef.current = Date.now();
    if (enabled) {
      startTimers();
    }
  }, [enabled, startTimers]);

  useEffect(() => {
    if (!enabled) {
      clearTimers();
      return;
    }

    // Start initial timer
    lastActivityRef.current = Date.now();
    startTimers();

    const handleActivity = () => {
      const now = Date.now();
      if (now - lastActivityRef.current < THROTTLE_MS) return;
      lastActivityRef.current = now;
      startTimers();
    };

    for (const event of ACTIVITY_EVENTS) {
      document.addEventListener(event, handleActivity, { passive: true });
    }

    return () => {
      clearTimers();
      for (const event of ACTIVITY_EVENTS) {
        document.removeEventListener(event, handleActivity);
      }
    };
  }, [enabled, startTimers, clearTimers]);

  return { resetTimer };
}
