import { describe, it, expect } from 'vitest';
import { detectBrowser, isBrowserSupported } from './browserDetect';

// Representative user-agent strings
const UA = {
  chrome120:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
  chrome89:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/89.0.4389.82 Safari/537.36',
  firefox100:
    'Mozilla/5.0 (X11; Linux x86_64; rv:100.0) Gecko/20100101 Firefox/100.0',
  firefox80:
    'Mozilla/5.0 (X11; Linux x86_64; rv:80.0) Gecko/20100101 Firefox/80.0',
  edge110:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36 Edg/110.0.1587.41',
  edge85:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/85.0.4183.121 Safari/537.36 Edg/85.0.564.63',
  safari16:
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Safari/605.1.15',
  safari13:
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/13.1.2 Safari/605.1.15',
  opera:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36 OPR/96.0.4693.80',
  unknown: 'SomeBot/1.0',
};

describe('detectBrowser', () => {
  it('detects supported Chrome', () => {
    const info = detectBrowser(UA.chrome120);
    expect(info.name).toBe('Chrome');
    expect(info.version).toBe(120);
    expect(info.isSupported).toBe(true);
  });

  it('detects unsupported Chrome', () => {
    const info = detectBrowser(UA.chrome89);
    expect(info.name).toBe('Chrome');
    expect(info.version).toBe(89);
    expect(info.isSupported).toBe(false);
  });

  it('detects supported Firefox', () => {
    const info = detectBrowser(UA.firefox100);
    expect(info.name).toBe('Firefox');
    expect(info.version).toBe(100);
    expect(info.isSupported).toBe(true);
  });

  it('detects unsupported Firefox', () => {
    const info = detectBrowser(UA.firefox80);
    expect(info.name).toBe('Firefox');
    expect(info.version).toBe(80);
    expect(info.isSupported).toBe(false);
  });

  it('detects supported Edge', () => {
    const info = detectBrowser(UA.edge110);
    expect(info.name).toBe('Edge');
    expect(info.version).toBe(110);
    expect(info.isSupported).toBe(true);
  });

  it('detects unsupported Edge', () => {
    const info = detectBrowser(UA.edge85);
    expect(info.name).toBe('Edge');
    expect(info.version).toBe(85);
    expect(info.isSupported).toBe(false);
  });

  it('detects supported Safari', () => {
    const info = detectBrowser(UA.safari16);
    expect(info.name).toBe('Safari');
    expect(info.version).toBe(16);
    expect(info.isSupported).toBe(true);
  });

  it('detects unsupported Safari', () => {
    const info = detectBrowser(UA.safari13);
    expect(info.name).toBe('Safari');
    expect(info.version).toBe(13);
    expect(info.isSupported).toBe(false);
  });

  it('identifies Opera as unsupported (not in supported list)', () => {
    const info = detectBrowser(UA.opera);
    expect(info.name).toBe('Opera');
    expect(info.isSupported).toBe(false);
  });

  it('returns Unknown for unrecognised user agents', () => {
    const info = detectBrowser(UA.unknown);
    expect(info.name).toBe('Unknown');
    expect(info.version).toBe(0);
    expect(info.isSupported).toBe(false);
  });
});

describe('isBrowserSupported', () => {
  it('returns true for a supported browser', () => {
    expect(isBrowserSupported(UA.chrome120)).toBe(true);
  });

  it('returns false for an unsupported browser', () => {
    expect(isBrowserSupported(UA.chrome89)).toBe(false);
  });
});
