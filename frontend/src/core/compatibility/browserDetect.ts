/**
 * Browser detection and compatibility checking.
 *
 * Minimum supported versions (Req 28.1–28.4):
 *   Chrome 90+, Firefox 88+, Edge 90+, Safari 14+
 *
 * Req 28.5 — detect unsupported browsers and surface a warning.
 */

export interface BrowserInfo {
  name: string;
  version: number;
  isSupported: boolean;
}

/** Minimum major versions we officially support. */
const MIN_VERSIONS: Record<string, number> = {
  Chrome: 90,
  Firefox: 88,
  Edge: 90,
  Safari: 14,
};

/**
 * Parse `navigator.userAgent` and return browser name + major version.
 *
 * Detection order matters — Edge and Opera include "Chrome" in their UA
 * strings, so they must be checked first.
 */
export function detectBrowser(ua: string = navigator.userAgent): BrowserInfo {
  let name = 'Unknown';
  let version = 0;

  if (/Edg\/(\d+)/.test(ua)) {
    name = 'Edge';
    version = parseInt(RegExp.$1, 10);
  } else if (/OPR\/(\d+)/.test(ua)) {
    name = 'Opera';
    version = parseInt(RegExp.$1, 10);
  } else if (/Chrome\/(\d+)/.test(ua)) {
    name = 'Chrome';
    version = parseInt(RegExp.$1, 10);
  } else if (/Version\/(\d+).*Safari/.test(ua)) {
    name = 'Safari';
    version = parseInt(RegExp.$1, 10);
  } else if (/Firefox\/(\d+)/.test(ua)) {
    name = 'Firefox';
    version = parseInt(RegExp.$1, 10);
  }

  const minVersion = MIN_VERSIONS[name];
  const isSupported = minVersion !== undefined && version >= minVersion;

  return { name, version, isSupported };
}

/** Convenience helper — returns `true` when the current browser meets our minimum bar. */
export function isBrowserSupported(ua?: string): boolean {
  return detectBrowser(ua).isSupported;
}
