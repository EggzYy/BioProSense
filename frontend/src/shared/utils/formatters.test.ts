import { describe, it, expect } from 'vitest';
import {
  formatDate,
  formatDateTime,
  formatTiter,
  formatVCD,
  formatPercentage,
  formatTemperature,
  formatNumber,
  formatDuration,
} from './formatters';

describe('formatDate', () => {
  it('formats a valid ISO string', () => {
    const result = formatDate('2026-03-14T10:30:00Z');
    expect(result).toContain('Mar');
    expect(result).toContain('14');
    expect(result).toContain('2026');
  });

  it('returns dash for null/undefined/empty', () => {
    expect(formatDate(null)).toBe('—');
    expect(formatDate(undefined)).toBe('—');
    expect(formatDate('')).toBe('—');
  });

  it('returns dash for invalid date string', () => {
    expect(formatDate('not-a-date')).toBe('—');
  });
});

describe('formatDateTime', () => {
  it('formats a valid ISO string with time', () => {
    const result = formatDateTime('2026-03-14T09:30:00Z');
    expect(result).toContain('2026');
    expect(result).toContain('Mar');
  });

  it('returns dash for null', () => {
    expect(formatDateTime(null)).toBe('—');
  });
});

describe('formatTiter', () => {
  it('formats a titer value with unit', () => {
    expect(formatTiter(3.456)).toBe('3.46 g/L');
  });

  it('formats zero', () => {
    expect(formatTiter(0)).toBe('0.00 g/L');
  });

  it('returns dash for null/undefined/NaN', () => {
    expect(formatTiter(null)).toBe('—');
    expect(formatTiter(undefined)).toBe('—');
    expect(formatTiter(NaN)).toBe('—');
  });
});

describe('formatVCD', () => {
  it('formats VCD with unit', () => {
    expect(formatVCD(12.345)).toBe('12.35 M cells/mL');
  });

  it('returns dash for null', () => {
    expect(formatVCD(null)).toBe('—');
  });
});

describe('formatPercentage', () => {
  it('formats percentage with 1 decimal', () => {
    expect(formatPercentage(95.67)).toBe('95.7%');
  });

  it('returns dash for null', () => {
    expect(formatPercentage(null)).toBe('—');
  });
});

describe('formatTemperature', () => {
  it('formats temperature with unit', () => {
    expect(formatTemperature(36.5)).toBe('36.5 °C');
  });

  it('returns dash for null', () => {
    expect(formatTemperature(null)).toBe('—');
  });
});

describe('formatNumber', () => {
  it('formats with default 2 decimals', () => {
    expect(formatNumber(3.14159)).toBe('3.14');
  });

  it('formats with custom decimals', () => {
    expect(formatNumber(3.14159, 4)).toBe('3.1416');
  });

  it('returns dash for null/NaN', () => {
    expect(formatNumber(null)).toBe('—');
    expect(formatNumber(NaN)).toBe('—');
  });
});

describe('formatDuration', () => {
  it('formats days and hours', () => {
    expect(formatDuration(336)).toBe('14d');
    expect(formatDuration(342)).toBe('14d 6h');
  });

  it('formats hours only when less than a day', () => {
    expect(formatDuration(5)).toBe('5h');
  });

  it('returns dash for null/negative', () => {
    expect(formatDuration(null)).toBe('—');
    expect(formatDuration(-1)).toBe('—');
  });

  it('handles zero', () => {
    expect(formatDuration(0)).toBe('0h');
  });
});
