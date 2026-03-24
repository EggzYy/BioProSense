/**
 * Centralised API error handler.
 *
 * Maps HTTP status codes and network errors to user-friendly messages
 * with actionable suggestions (Requirements 19.1-19.6).
 */

import { type AxiosError } from 'axios';
import type { ApiResponse } from '@/types';

export interface AppError {
  /** Short user-facing message */
  message: string;
  /** Actionable suggestion */
  suggestion: string;
  /** Original HTTP status (undefined for network errors) */
  status?: number;
  /** Field-level validation errors from 422 responses */
  fieldErrors?: Record<string, string[]>;
}

/**
 * Convert an Axios error into a structured AppError.
 * Never exposes raw stack traces or internal details to the UI.
 */
export function handleApiError(error: AxiosError<ApiResponse>): AppError {
  // Network error – no response received
  if (!error.response) {
    return {
      message: 'Unable to reach the server.',
      suggestion: 'Check your network connection and try again.',
    };
  }

  const { status, data } = error.response;

  switch (status) {
    case 400:
      return {
        status,
        message: sanitiseErrorText(data?.error, 'Invalid request.'),
        suggestion: 'Check your input and try again.',
      };

    case 401:
      return {
        status,
        message: 'Your session has expired.',
        suggestion: 'Please log in again to continue.',
      };

    case 403:
      return {
        status,
        message: 'Access denied.',
        suggestion: 'You do not have permission to perform this action. Contact your administrator if you believe this is an error.',
      };

    case 404:
      return {
        status,
        message: 'Resource not found.',
        suggestion: 'The item you requested may have been removed or does not exist.',
      };

    case 422: {
      // Extract field-level validation errors from the backend envelope or FastAPI detail
      const fieldErrors = parseValidationErrors(data);
      const hasFieldErrors = Object.keys(fieldErrors).length > 0;
      // Use the API envelope error message when available (e.g. business-rule
      // violations like "Need at least 5 batches"), otherwise fall back to the
      // generic field-validation message.
      const message = hasFieldErrors
        ? 'Some fields contain invalid values.'
        : sanitiseErrorText(data?.error, 'The request could not be processed.');
      const suggestion = hasFieldErrors
        ? 'Correct the highlighted fields and try again.'
        : 'Check your input and try again.';
      return {
        status,
        message,
        suggestion,
        fieldErrors: hasFieldErrors ? fieldErrors : undefined,
      };
    }

    case 500:
      return {
        status,
        message: 'An unexpected server error occurred.',
        suggestion: 'Please try again later. If the problem persists, contact support.',
      };

    case 503:
      return {
        status,
        message: 'Service temporarily unavailable.',
        suggestion: 'The server is undergoing maintenance. Please retry in a few minutes.',
      };

    default:
      return {
        status,
        message: sanitiseErrorText(data?.error, `Request failed (${status}).`),
        suggestion: 'Please try again. If the problem persists, contact support.',
      };
  }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Patterns that indicate stack traces or raw technical internals. */
const TECHNICAL_PATTERNS: RegExp[] = [
  /\bat\s+\S+\s*\(/i,   // "at SomeFunction ("
  /Error:\s/,            // "Error: something"
  /node_modules/i,
  /\.\w{2,4}:\d+/,      // file.ts:42, file.py:10
  /Traceback/i,
  /stack\s*trace/i,
];

/**
 * Return `text` only when it looks like a safe, user-facing string.
 * Falls back to `fallback` when the text is missing or contains
 * stack-trace / technical patterns (Requirement 19.6).
 */
function sanitiseErrorText(text: string | undefined, fallback: string): string {
  if (typeof text !== 'string' || text.length === 0) return fallback;
  if (TECHNICAL_PATTERNS.some((re) => re.test(text))) return fallback;
  return text;
}

interface FastAPIValidationDetail {
  loc: (string | number)[];
  msg: string;
  type: string;
}

function parseValidationErrors(data: ApiResponse | undefined): Record<string, string[]> {
  const result: Record<string, string[]> = {};
  if (!data) return result;

  // FastAPI returns { detail: [...] } for 422
  const detail = (data as unknown as { detail?: FastAPIValidationDetail[] }).detail;
  if (Array.isArray(detail)) {
    for (const err of detail) {
      const field = err.loc.filter((l) => typeof l === 'string').join('.');
      const key = field || '_root';
      (result[key] ??= []).push(err.msg);
    }
  }

  return result;
}
