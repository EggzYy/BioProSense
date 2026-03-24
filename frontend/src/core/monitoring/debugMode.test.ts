import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// ---------------------------------------------------------------------------
// We test the debug mode module by dynamically importing a fresh copy for each
// test so that internal module state (debugActive, patched console) resets.
// ---------------------------------------------------------------------------

/** Helper: set `window.location.search` to a given query string. */
function setSearch(search: string) {
  Object.defineProperty(window, 'location', {
    writable: true,
    value: { ...window.location, search },
  });
}

describe('debugMode', () => {
  let consoleSpy: ReturnType<typeof vi.spyOn>;
  let consoleDebugSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    sessionStorage.clear();
    consoleSpy = vi.spyOn(console, 'info').mockImplementation(() => {});
    consoleDebugSpy = vi.spyOn(console, 'debug').mockImplementation(() => {});
    setSearch('');
    // Clean global
    delete (window as unknown as Record<string, unknown>).__BIOPROSENSE_DEBUG;
  });

  afterEach(() => {
    consoleSpy.mockRestore();
    consoleDebugSpy.mockRestore();
    vi.resetModules();
  });

  async function loadModule() {
    // Force a fresh module evaluation each time
    vi.resetModules();
    return await import('./debugMode');
  }

  // ── URL parameter tests ──────────────────────────────────────────

  it('enables debug mode when ?debug=true is in the URL', async () => {
    setSearch('?debug=true');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(mod.isDebugMode()).toBe(true);
    expect(sessionStorage.getItem('debug_mode')).toBe('true');
  });

  it('disables debug mode when ?debug=false is in the URL', async () => {
    // Pre-seed sessionStorage as enabled
    sessionStorage.setItem('debug_mode', 'true');
    setSearch('?debug=false');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(mod.isDebugMode()).toBe(false);
    expect(sessionStorage.getItem('debug_mode')).toBe('false');
  });

  // ── sessionStorage fallback ──────────────────────────────────────

  it('falls back to sessionStorage when no URL parameter is present', async () => {
    sessionStorage.setItem('debug_mode', 'true');
    setSearch('');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(mod.isDebugMode()).toBe(true);
  });

  it('defaults to inactive when sessionStorage is empty and no URL param', async () => {
    setSearch('');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(mod.isDebugMode()).toBe(false);
  });

  // ── sessionStorage persistence ───────────────────────────────────

  it('persists debug state in sessionStorage across calls', async () => {
    setSearch('?debug=true');
    const mod1 = await loadModule();
    mod1.initDebugMode();
    expect(sessionStorage.getItem('debug_mode')).toBe('true');

    // Second load without URL param — should still be enabled via storage
    setSearch('');
    const mod2 = await loadModule();
    mod2.initDebugMode();
    expect(mod2.isDebugMode()).toBe(true);
  });

  // ── debugLog behaviour ───────────────────────────────────────────

  it('debugLog only logs when debug mode is active', async () => {
    setSearch('?debug=true');
    const mod = await loadModule();
    mod.initDebugMode();

    mod.debugLog('API', 'test message');
    // console.debug is patched, so it should have been called
    expect(consoleDebugSpy).toHaveBeenCalled();
  });

  it('debugLog is silent when debug mode is inactive', async () => {
    setSearch('');
    const mod = await loadModule();
    mod.initDebugMode();

    mod.debugLog('API', 'should not appear');
    expect(consoleDebugSpy).not.toHaveBeenCalled();
  });

  // ── Banner message ───────────────────────────────────────────────

  it('logs banner message when debug mode is activated', async () => {
    setSearch('?debug=true');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(consoleSpy).toHaveBeenCalledWith(
      '[BioProSense Debug Mode] Enabled — verbose logging active',
    );
  });

  it('does not log banner when debug mode is inactive', async () => {
    setSearch('');
    const mod = await loadModule();
    mod.initDebugMode();

    expect(consoleSpy).not.toHaveBeenCalled();
  });

  // ── isDebugMode returns correct state ────────────────────────────

  it('isDebugMode returns true when enabled', async () => {
    setSearch('?debug=true');
    const mod = await loadModule();
    mod.initDebugMode();
    expect(mod.isDebugMode()).toBe(true);
  });

  it('isDebugMode returns false when disabled', async () => {
    setSearch('?debug=false');
    const mod = await loadModule();
    mod.initDebugMode();
    expect(mod.isDebugMode()).toBe(false);
  });

  // ── Global window flag ───────────────────────────────────────────

  it('exposes window.__BIOPROSENSE_DEBUG when enabled', async () => {
    setSearch('?debug=true');
    const mod = await loadModule();
    mod.initDebugMode();
    expect((window as unknown as Record<string, unknown>).__BIOPROSENSE_DEBUG).toBe(true);
  });

  it('sets window.__BIOPROSENSE_DEBUG to false when disabled', async () => {
    setSearch('');
    const mod = await loadModule();
    mod.initDebugMode();
    expect((window as unknown as Record<string, unknown>).__BIOPROSENSE_DEBUG).toBe(false);
  });
});
