import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { applyPolyfills } from './polyfills';

describe('applyPolyfills', () => {
  // ------------------------------------------------------------------
  // Calling on a modern environment should be a no-op and never throw
  // ------------------------------------------------------------------
  it('does not throw when all features already exist', () => {
    expect(() => applyPolyfills()).not.toThrow();
  });

  it('is safe to call multiple times', () => {
    applyPolyfills();
    applyPolyfills();
    // No error, no side-effects on second call
    expect(true).toBe(true);
  });

  // ------------------------------------------------------------------
  // Array.prototype.at polyfill
  // ------------------------------------------------------------------
  describe('Array.prototype.at polyfill', () => {
    const originalAt = Array.prototype.at;

    beforeEach(() => {
      // Remove native implementation
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      delete (Array.prototype as any).at;
    });

    afterEach(() => {
      // Restore native implementation
      Array.prototype.at = originalAt;
    });

    it('polyfills Array.prototype.at when missing', () => {
      expect(Array.prototype.at).toBeUndefined();
      applyPolyfills();
      expect(typeof Array.prototype.at).toBe('function');
    });

    it('returns correct values for positive and negative indices', () => {
      applyPolyfills();
      const arr = [10, 20, 30];
      expect(arr.at(0)).toBe(10);
      expect(arr.at(2)).toBe(30);
      expect(arr.at(-1)).toBe(30);
      expect(arr.at(-3)).toBe(10);
    });

    it('returns undefined for out-of-range indices', () => {
      applyPolyfills();
      const arr = [1, 2];
      expect(arr.at(5)).toBeUndefined();
      expect(arr.at(-5)).toBeUndefined();
    });
  });

  // ------------------------------------------------------------------
  // Object.hasOwn polyfill
  // ------------------------------------------------------------------
  describe('Object.hasOwn polyfill', () => {
    const originalHasOwn = Object.hasOwn;

    beforeEach(() => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      delete (Object as any).hasOwn;
    });

    afterEach(() => {
      Object.hasOwn = originalHasOwn;
    });

    it('polyfills Object.hasOwn when missing', () => {
      expect(Object.hasOwn).toBeUndefined();
      applyPolyfills();
      expect(typeof Object.hasOwn).toBe('function');
    });

    it('correctly detects own properties', () => {
      applyPolyfills();
      const obj = { a: 1 };
      expect(Object.hasOwn(obj, 'a')).toBe(true);
      expect(Object.hasOwn(obj, 'b')).toBe(false);
      expect(Object.hasOwn(obj, 'toString')).toBe(false);
    });
  });

  // ------------------------------------------------------------------
  // structuredClone polyfill
  // ------------------------------------------------------------------
  describe('structuredClone polyfill', () => {
    const originalStructuredClone = globalThis.structuredClone;

    beforeEach(() => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      delete (globalThis as any).structuredClone;
    });

    afterEach(() => {
      globalThis.structuredClone = originalStructuredClone;
    });

    it('polyfills structuredClone when missing', () => {
      expect(globalThis.structuredClone).toBeUndefined();
      applyPolyfills();
      expect(typeof globalThis.structuredClone).toBe('function');
    });

    it('deep-clones objects', () => {
      applyPolyfills();
      const original = { a: 1, nested: { b: 2 } };
      const clone = structuredClone(original);
      expect(clone).toEqual(original);
      expect(clone).not.toBe(original);
      expect(clone.nested).not.toBe(original.nested);
    });
  });

  // ------------------------------------------------------------------
  // AbortSignal.timeout polyfill
  // ------------------------------------------------------------------
  describe('AbortSignal.timeout polyfill', () => {
    const originalTimeout = AbortSignal.timeout;

    beforeEach(() => {
      vi.useFakeTimers();
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      delete (AbortSignal as any).timeout;
    });

    afterEach(() => {
      vi.useRealTimers();
      AbortSignal.timeout = originalTimeout;
    });

    it('polyfills AbortSignal.timeout when missing', () => {
      expect(AbortSignal.timeout).toBeUndefined();
      applyPolyfills();
      expect(typeof AbortSignal.timeout).toBe('function');
    });

    it('returns an AbortSignal that aborts after the given ms', () => {
      applyPolyfills();
      const signal = AbortSignal.timeout(1000);
      expect(signal.aborted).toBe(false);
      vi.advanceTimersByTime(1000);
      expect(signal.aborted).toBe(true);
    });
  });

  // ------------------------------------------------------------------
  // Promise.allSettled polyfill
  // ------------------------------------------------------------------
  describe('Promise.allSettled polyfill', () => {
    const originalAllSettled = Promise.allSettled;

    beforeEach(() => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      delete (Promise as any).allSettled;
    });

    afterEach(() => {
      Promise.allSettled = originalAllSettled;
    });

    it('polyfills Promise.allSettled when missing', () => {
      expect(Promise.allSettled).toBeUndefined();
      applyPolyfills();
      expect(typeof Promise.allSettled).toBe('function');
    });

    it('settles all promises with correct statuses', async () => {
      applyPolyfills();
      const results = await Promise.allSettled([
        Promise.resolve(42),
        Promise.reject(new Error('fail')),
        Promise.resolve('ok'),
      ]);

      expect(results).toHaveLength(3);
      expect(results[0]).toEqual({ status: 'fulfilled', value: 42 });
      expect(results[1].status).toBe('rejected');
      expect((results[1] as PromiseRejectedResult).reason).toBeInstanceOf(Error);
      expect(results[2]).toEqual({ status: 'fulfilled', value: 'ok' });
    });
  });
});
