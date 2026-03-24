/**
 * Input sanitization utilities for XSS prevention.
 *
 * React's JSX escaping handles most XSS vectors automatically.
 * These utilities cover edge cases: URL validation, text sent to APIs,
 * and any potential raw HTML rendering.
 *
 * Req 26.3 — Sanitize all user inputs before rendering to prevent XSS.
 */

/** HTML entity map for escaping. */
const HTML_ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#x27;',
  '/': '&#x2F;',
};

const HTML_ESCAPE_RE = /[&<>"'/]/g;

/**
 * Escape HTML entities in a string.
 * Converts characters that could be interpreted as HTML markup into
 * their entity equivalents.
 */
export function escapeHtml(str: string): string {
  if (!str) return str;
  return str.replace(HTML_ESCAPE_RE, (char) => HTML_ESCAPE_MAP[char] ?? char);
}

/**
 * Strip HTML tags from a string, returning plain text.
 * Removes all `<...>` sequences including self-closing tags.
 */
export function stripHtmlTags(str: string): string {
  if (!str) return str;
  return str.replace(/<[^>]*>/g, '');
}

/**
 * Sanitize a user text input before rendering or sending to the API.
 *
 * - Strips HTML tags
 * - Trims leading/trailing whitespace
 * - Removes null bytes
 */
export function sanitizeInput(input: string): string {
  if (!input) return input;
  return stripHtmlTags(input)
    .replace(/\0/g, '') // remove null bytes
    .trim();
}

/** Protocols allowed in sanitized URLs. */
const SAFE_URL_PROTOCOLS = ['http:', 'https:'];

/**
 * Sanitize a URL string.
 *
 * - Only allows `http:` and `https:` protocols
 * - Rejects `javascript:`, `data:`, `vbscript:`, etc.
 * - Returns empty string for invalid or dangerous URLs
 */
export function sanitizeUrl(url: string): string {
  if (!url) return '';

  const trimmed = url.trim();
  if (!trimmed) return '';

  try {
    const parsed = new URL(trimmed);
    if (!SAFE_URL_PROTOCOLS.includes(parsed.protocol)) {
      return '';
    }
    return parsed.href;
  } catch {
    // Relative URLs are fine — they can't carry a dangerous protocol
    if (trimmed.startsWith('/') || trimmed.startsWith('./') || trimmed.startsWith('../')) {
      return trimmed;
    }
    return '';
  }
}
