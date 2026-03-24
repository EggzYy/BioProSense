import { describe, it, expect } from 'vitest';
import { required, numericRange, stringLength, email, pattern } from './validators';

describe('required', () => {
  it('returns null for non-empty values', () => {
    expect(required('hello')).toBeNull();
    expect(required(0)).toBeNull();
    expect(required(false)).toBeNull();
  });

  it('returns error for null/undefined/empty string', () => {
    expect(required(null)).toBe('This field is required');
    expect(required(undefined)).toBe('This field is required');
    expect(required('')).toBe('This field is required');
    expect(required('   ')).toBe('This field is required');
  });

  it('uses custom field name', () => {
    expect(required(null, 'Product')).toBe('Product is required');
  });
});

describe('numericRange', () => {
  it('returns null for value within range', () => {
    expect(numericRange(5, 0, 10)).toBeNull();
    expect(numericRange(0, 0, 10)).toBeNull();
    expect(numericRange(10, 0, 10)).toBeNull();
  });

  it('returns error for value below min', () => {
    expect(numericRange(-1, 0, 10, 'Duration')).toBe('Duration must be at least 0');
  });

  it('returns error for value above max', () => {
    expect(numericRange(11, 0, 10, 'Duration')).toBe('Duration must be at most 10');
  });

  it('returns error for null/NaN', () => {
    expect(numericRange(null, 0, 10, 'Value')).toBe('Value is required');
    expect(numericRange(NaN, 0, 10, 'Value')).toBe('Value must be a number');
  });

  it('validates sampling_frequency range (0.0167 to 1.0)', () => {
    expect(numericRange(0.5, 0.0167, 1.0, 'Sampling frequency')).toBeNull();
    expect(numericRange(0.01, 0.0167, 1.0, 'Sampling frequency')).toBe(
      'Sampling frequency must be at least 0.0167',
    );
    expect(numericRange(1.5, 0.0167, 1.0, 'Sampling frequency')).toBe(
      'Sampling frequency must be at most 1',
    );
  });
});

describe('stringLength', () => {
  it('returns null for valid length', () => {
    expect(stringLength('hello', 1, 100)).toBeNull();
  });

  it('returns error for too short', () => {
    expect(stringLength('', 1, 100, 'Name')).toBe('Name must be at least 1 characters');
  });

  it('returns error for too long', () => {
    expect(stringLength('abcdef', 1, 3, 'Name')).toBe('Name must be at most 3 characters');
  });

  it('returns error for null', () => {
    expect(stringLength(null, 1, 100, 'Name')).toBe('Name must be at least 1 characters');
  });
});

describe('email', () => {
  it('returns null for valid email', () => {
    expect(email('user@example.com')).toBeNull();
  });

  it('returns error for invalid email', () => {
    expect(email('not-an-email')).toBe('Email must be a valid email address');
    expect(email('missing@domain')).toBe('Email must be a valid email address');
  });

  it('returns error for empty', () => {
    expect(email('')).toBe('Email is required');
    expect(email(null)).toBe('Email is required');
  });
});

describe('pattern', () => {
  it('returns null when pattern matches', () => {
    expect(pattern('BATCH-001', /^BATCH-\d+$/, 'Invalid batch ID')).toBeNull();
  });

  it('returns error message when pattern does not match', () => {
    expect(pattern('invalid', /^BATCH-\d+$/, 'Invalid batch ID')).toBe('Invalid batch ID');
  });

  it('returns error for empty/null', () => {
    expect(pattern('', /^.+$/, 'Required')).toBe('Required');
    expect(pattern(null, /^.+$/, 'Required')).toBe('Required');
  });
});
