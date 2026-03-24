/**
 * Runtime API polyfills for older browsers.
 *
 * Req 28.7 — include appropriate polyfills for missing JS features.
 * Req 28.10 — tested for cross-browser compatibility.
 *
 * Each polyfill is guarded by feature detection so it only loads when
 * the native implementation is absent. Vite 8 handles syntax transforms;
 * these cover runtime APIs only.
 */

/* ------------------------------------------------------------------ */
/*  globalThis                                                         */
/* ------------------------------------------------------------------ */
function polyfillGlobalThis(): void {
  if (typeof globalThis === 'undefined') {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (window as any).globalThis = window;
  }
}

/* ------------------------------------------------------------------ */
/*  Array.prototype.at                                                 */
/* ------------------------------------------------------------------ */
function polyfillArrayAt(): void {
  if (typeof Array.prototype.at !== 'function') {
     
    Array.prototype.at = function <T>(this: T[], index: number): T | undefined {
      const len = this.length;
      const i = index >= 0 ? index : len + index;
      if (i < 0 || i >= len) return undefined;
      return this[i];
    };
  }
}

/* ------------------------------------------------------------------ */
/*  Object.hasOwn                                                      */
/* ------------------------------------------------------------------ */
function polyfillObjectHasOwn(): void {
  if (typeof Object.hasOwn !== 'function') {
    Object.hasOwn = function (obj: object, prop: PropertyKey): boolean {
      return Object.prototype.hasOwnProperty.call(obj, prop);
    };
  }
}

/* ------------------------------------------------------------------ */
/*  structuredClone                                                    */
/* ------------------------------------------------------------------ */
function polyfillStructuredClone(): void {
  if (typeof structuredClone !== 'function') {
    // Lightweight fallback using JSON round-trip.
    // Covers plain objects, arrays, and JSON-safe primitives which is
    // sufficient for the dashboard's use-cases.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (globalThis as any).structuredClone = function <T>(value: T): T {
      return JSON.parse(JSON.stringify(value));
    };
  }
}

/* ------------------------------------------------------------------ */
/*  AbortSignal.timeout                                                */
/* ------------------------------------------------------------------ */
function polyfillAbortSignalTimeout(): void {
  if (typeof AbortSignal.timeout !== 'function') {
    AbortSignal.timeout = function (ms: number): AbortSignal {
      const controller = new AbortController();
      setTimeout(() => controller.abort(new DOMException('TimeoutError', 'TimeoutError')), ms);
      return controller.signal;
    };
  }
}

/* ------------------------------------------------------------------ */
/*  Promise.allSettled                                                 */
/* ------------------------------------------------------------------ */
function polyfillPromiseAllSettled(): void {
  if (typeof Promise.allSettled !== 'function') {
    Promise.allSettled = function <T extends readonly unknown[]>(
      promises: T,
    ): Promise<{ -readonly [K in keyof T]: PromiseSettledResult<Awaited<T[K]>> }> {
      return Promise.all(
        Array.from(promises).map((p) =>
          Promise.resolve(p).then(
            (value) => ({ status: 'fulfilled' as const, value }),
            (reason) => ({ status: 'rejected' as const, reason }),
          ),
        ),
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
      ) as any;
    };
  }
}

/* ------------------------------------------------------------------ */
/*  Public entry point                                                 */
/* ------------------------------------------------------------------ */

/**
 * Apply all runtime polyfills. Safe to call multiple times — each
 * polyfill is only installed when the native API is missing.
 */
export function applyPolyfills(): void {
  polyfillGlobalThis();
  polyfillArrayAt();
  polyfillObjectHasOwn();
  polyfillStructuredClone();
  polyfillAbortSignalTimeout();
  polyfillPromiseAllSettled();
}
