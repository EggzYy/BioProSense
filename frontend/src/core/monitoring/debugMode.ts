/**
 * Runtime debug mode utility for BioProSense frontend.
 *
 * Enables verbose console logging via URL parameter `?debug=true`
 * without requiring env var changes. Debug state persists in
 * sessionStorage so it survives page navigations within the session.
 *
 * Usage:
 *   - Navigate to any page with `?debug=true` to enable
 *   - Navigate with `?debug=false` to explicitly disable
 *   - Call `isDebugMode()` anywhere to check current state
 *   - Call `debugLog(category, ...args)` for conditional logging
 *
 * Req 29.7, 29.8
 */

const SESSION_KEY = 'debug_mode';
const BANNER = '[BioProSense Debug Mode] Enabled — verbose logging active';

let debugActive = false;
let originalConsoleDebug: (typeof console)['debug'] | null = null;

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/**
 * Read the `?debug` URL parameter and update sessionStorage + internal state.
 * Call once at app startup (before other monitoring services).
 */
export function initDebugMode(): void {
  const urlParam = getUrlParam();

  if (urlParam === 'true') {
    sessionStorage.setItem(SESSION_KEY, 'true');
  } else if (urlParam === 'false') {
    sessionStorage.setItem(SESSION_KEY, 'false');
  }
  // If no URL param, fall through to whatever sessionStorage already holds.

  debugActive = sessionStorage.getItem(SESSION_KEY) === 'true';

  if (debugActive) {
    patchConsoleDebug();
    console.info(BANNER);
  } else {
    restoreConsoleDebug();
  }

  // Expose global for devtools programmatic access
  (window as WindowWithDebug).__BIOPROSENSE_DEBUG = debugActive;
}

/** Returns `true` when debug mode is currently active. */
export function isDebugMode(): boolean {
  return debugActive;
}

/**
 * Conditional logger — only emits when debug mode is active.
 *
 * @param category  Short tag for filtering, e.g. "API", "WS", "Auth"
 * @param args      Arbitrary data to log
 */
export function debugLog(category: string, ...args: unknown[]): void {
  if (!debugActive) return;
  console.debug(`[DEBUG:${category}]`, ...args);
}

// ---------------------------------------------------------------------------
// Internals
// ---------------------------------------------------------------------------

function getUrlParam(): string | null {
  try {
    const params = new URLSearchParams(window.location.search);
    return params.get('debug');
  } catch {
    return null;
  }
}

function patchConsoleDebug(): void {
  if (originalConsoleDebug) return; // already patched
  originalConsoleDebug = console.debug;
  const orig = originalConsoleDebug;
  console.debug = (...args: unknown[]) => {
    // Prefix with [DEBUG] for easy filtering, unless already prefixed
    const first = typeof args[0] === 'string' && args[0].startsWith('[DEBUG') ? args[0] : undefined;
    if (first !== undefined) {
      orig.apply(console, args);
    } else {
      orig.apply(console, ['[DEBUG]', ...args]);
    }
  };
}

function restoreConsoleDebug(): void {
  if (originalConsoleDebug) {
    console.debug = originalConsoleDebug;
    originalConsoleDebug = null;
  }
}

// ---------------------------------------------------------------------------
// Type augmentation for the global flag
// ---------------------------------------------------------------------------

interface WindowWithDebug extends Window {
  __BIOPROSENSE_DEBUG?: boolean;
}
