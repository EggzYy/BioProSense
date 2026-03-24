/**
 * Tests for input sanitization utilities.
 * Validates: Requirement 26.3 — XSS prevention via input sanitization.
 */
import { describe, it, expect } from 'vitest';
import { escapeHtml, stripHtmlTags, sanitizeInput, sanitizeUrl } from './sanitize';

describe('escapeHtml', () => {
  it('escapes HTML-significant characters', () => {
    expect(escapeHtml('<script>alert("xss")</script>')).toBe(
      '&lt;script&gt;alert(&quot;xss&quot;)&lt;&#x2F;script&gt;',
    );
  });

  it('escapes ampersands', () => {
    expect(escapeHtml('a & b')).toBe('a &amp; b');
  });

  it('escapes single quotes', () => {
    expect(escapeHtml("it's")).toBe('it&#x27;s');
  });

  it('returns empty/falsy values unchanged', () => {
    expect(escapeHtml('')).toBe('');
  });

  it('leaves safe strings unchanged', () => {
    expect(escapeHtml('hello world 123')).toBe('hello world 123');
  });
});

describe('stripHtmlTags', () => {
  it('removes HTML tags', () => {
    expect(stripHtmlTags('<b>bold</b>')).toBe('bold');
  });

  it('removes self-closing tags', () => {
    expect(stripHtmlTags('line<br/>break')).toBe('linebreak');
  });

  it('removes nested tags', () => {
    expect(stripHtmlTags('<div><span>text</span></div>')).toBe('text');
  });

  it('removes script tags with content', () => {
    expect(stripHtmlTags('<script>alert(1)</script>safe')).toBe('alert(1)safe');
  });

  it('returns empty/falsy values unchanged', () => {
    expect(stripHtmlTags('')).toBe('');
  });
});

describe('sanitizeInput', () => {
  it('strips HTML tags and trims whitespace', () => {
    expect(sanitizeInput('  <b>hello</b>  ')).toBe('hello');
  });

  it('removes null bytes', () => {
    expect(sanitizeInput('test\0value')).toBe('testvalue');
  });

  it('handles script injection attempts', () => {
    expect(sanitizeInput('<script>alert("xss")</script>')).toBe('alert("xss")');
  });

  it('preserves normal text', () => {
    expect(sanitizeInput('Plant-A')).toBe('Plant-A');
    expect(sanitizeInput('mAb-A')).toBe('mAb-A');
    expect(sanitizeInput('FAC-001')).toBe('FAC-001');
  });

  it('returns empty/falsy values unchanged', () => {
    expect(sanitizeInput('')).toBe('');
  });

  it('handles event handler injection', () => {
    expect(sanitizeInput('<img onerror="alert(1)" src=x>')).toBe('');
  });
});

describe('sanitizeUrl', () => {
  it('allows http URLs', () => {
    expect(sanitizeUrl('http://example.com')).toBe('http://example.com/');
  });

  it('allows https URLs', () => {
    expect(sanitizeUrl('https://example.com/path?q=1')).toBe('https://example.com/path?q=1');
  });

  it('rejects javascript: protocol', () => {
    expect(sanitizeUrl('javascript:alert(1)')).toBe('');
  });

  it('rejects data: protocol', () => {
    expect(sanitizeUrl('data:text/html,<script>alert(1)</script>')).toBe('');
  });

  it('rejects vbscript: protocol', () => {
    expect(sanitizeUrl('vbscript:msgbox("xss")')).toBe('');
  });

  it('allows relative URLs starting with /', () => {
    expect(sanitizeUrl('/api/v1/batches')).toBe('/api/v1/batches');
  });

  it('allows relative URLs starting with ./', () => {
    expect(sanitizeUrl('./page')).toBe('./page');
  });

  it('returns empty string for empty input', () => {
    expect(sanitizeUrl('')).toBe('');
  });

  it('returns empty string for malformed URLs', () => {
    expect(sanitizeUrl('not a url at all')).toBe('');
  });

  it('trims whitespace before validation', () => {
    expect(sanitizeUrl('  https://example.com  ')).toBe('https://example.com/');
  });
});
