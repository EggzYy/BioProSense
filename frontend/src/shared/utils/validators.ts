/**
 * Form validation utilities for the BioProSense frontend.
 *
 * Each validator returns an error message string on failure, or null on success.
 */

export type ValidationResult = string | null;

/** Validate that a field is not empty / blank. */
export function required(value: unknown, fieldName = 'This field'): ValidationResult {
  if (value == null) return `${fieldName} is required`;
  if (typeof value === 'string' && value.trim() === '') return `${fieldName} is required`;
  return null;
}

/** Validate that a numeric value falls within [min, max]. */
export function numericRange(
  value: number | null | undefined,
  min: number,
  max: number,
  fieldName = 'Value',
): ValidationResult {
  if (value == null) return `${fieldName} is required`;
  if (isNaN(value)) return `${fieldName} must be a number`;
  if (value < min) return `${fieldName} must be at least ${min}`;
  if (value > max) return `${fieldName} must be at most ${max}`;
  return null;
}

/** Validate string length within [min, max]. */
export function stringLength(
  value: string | null | undefined,
  min: number,
  max: number,
  fieldName = 'Value',
): ValidationResult {
  if (value == null || value.length < min) return `${fieldName} must be at least ${min} characters`;
  if (value.length > max) return `${fieldName} must be at most ${max} characters`;
  return null;
}

/** Validate an email address format. */
export function email(value: string | null | undefined, fieldName = 'Email'): ValidationResult {
  if (!value) return `${fieldName} is required`;
  // Simple but practical email regex
  const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  if (!re.test(value)) return `${fieldName} must be a valid email address`;
  return null;
}

/** Validate a value against a regex pattern. */
export function pattern(
  value: string | null | undefined,
  regex: RegExp,
  message: string,
): ValidationResult {
  if (!value) return message;
  if (!regex.test(value)) return message;
  return null;
}
