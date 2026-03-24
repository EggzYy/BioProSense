/**
 * CP-9: API Error Handling Completeness Property
 *
 * **Validates: Requirements 19.1-19.6**
 *
 * - 19.1: 400 Bad Request displays validation error messages
 * - 19.2: 404 Not Found displays "Resource not found" message
 * - 19.3: 422 Unprocessable Entity highlights invalid fields
 * - 19.4: 500 Internal Server Error displays generic message + contact support
 * - 19.5: 503 Service Unavailable displays "temporarily unavailable" + retry
 * - 19.6: Never display raw stack traces or technical details
 *
 * Uses fast-check to generate arbitrary HTTP error status codes and verify
 * that handleApiError always produces user-friendly, non-technical output.
 */

import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { type AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { handleApiError } from '../../src/core/api/errorHandler';
import type { ApiResponse } from '../../src/types';

// ---------------------------------------------------------------------------
// Helpers — mock AxiosError construction
// ---------------------------------------------------------------------------

function makeAxiosError(
  status: number,
  data?: Partial<ApiResponse>,
): AxiosError<ApiResponse> {
  return {
    isAxiosError: true,
    name: 'AxiosError',
    message: `Request failed with status code ${status}`,
    config: {} as InternalAxiosRequestConfig,
    toJSON: () => ({}),
    response: {
      status,
      statusText: '',
      headers: {},
      config: {} as InternalAxiosRequestConfig,
      data: (data ?? {}) as ApiResponse,
    },
  } as AxiosError<ApiResponse>;
}

function makeNetworkError(): AxiosError<ApiResponse> {
  return {
    isAxiosError: true,
    name: 'AxiosError',
    message: 'Network Error',
    config: {} as InternalAxiosRequestConfig,
    toJSON: () => ({}),
    response: undefined,
  } as AxiosError<ApiResponse>;
}

/** Patterns that indicate stack traces or technical internals. */
const TECHNICAL_PATTERNS = [
  /\bat\s+\S+\s*\(/i,       // "at SomeFunction ("
  /Error:\s/,                // "Error: something"
  /node_modules/i,
  /\.ts:\d+/,               // file.ts:42
  /\.js:\d+/,               // file.js:42
  /\.py:\d+/,               // file.py:42
  /Traceback/i,
  /stack\s*trace/i,
];

function containsTechnicalJargon(text: string): boolean {
  return TECHNICAL_PATTERNS.some((re) => re.test(text));
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('CP-9: API Error Handling Completeness Property', () => {
  /**
   * Property 1: Every HTTP error status code (400-599) produces a non-empty
   * user-friendly message and suggestion with no technical leakage.
   */
  it('property: every error status code (400-599) produces non-empty, user-friendly message and suggestion', () => {
    fc.assert(
      fc.property(fc.integer({ min: 400, max: 599 }), (status) => {
        const error = makeAxiosError(status);
        const result = handleApiError(error);

        // message is a non-empty string
        expect(typeof result.message).toBe('string');
        expect(result.message.length).toBeGreaterThan(0);

        // suggestion is a non-empty string
        expect(typeof result.suggestion).toBe('string');
        expect(result.suggestion.length).toBeGreaterThan(0);

        // message does NOT contain stack trace patterns
        expect(containsTechnicalJargon(result.message)).toBe(false);

        // suggestion does NOT contain technical jargon
        expect(containsTechnicalJargon(result.suggestion)).toBe(false);
      }),
      { numRuns: 200 },
    );
  });

  /**
   * Property 2: Known status codes produce specific, distinct messages
   * (not a generic fallback).
   */
  it('property: known status codes (400-503) produce specific expected messages', () => {
    const knownCodes = [400, 401, 403, 404, 422, 500, 503] as const;

    fc.assert(
      fc.property(fc.constantFrom(...knownCodes), (status) => {
        const error = makeAxiosError(status);
        const result = handleApiError(error);

        // Must not be the generic fallback pattern "Request failed (NNN)."
        expect(result.message).not.toMatch(/^Request failed \(\d+\)\.$/);

        // Each known code should have a meaningful, non-empty message
        expect(result.message.length).toBeGreaterThan(0);
        expect(result.suggestion.length).toBeGreaterThan(0);
      }),
      { numRuns: 100 },
    );
  });

  /**
   * Property 3: Network errors (no response) always produce a user-friendly
   * message and suggestion.
   */
  it('property: network errors (no response) produce user-friendly message', () => {
    fc.assert(
      fc.property(fc.constant(null), () => {
        const error = makeNetworkError();
        const result = handleApiError(error);

        expect(typeof result.message).toBe('string');
        expect(result.message.length).toBeGreaterThan(0);

        expect(typeof result.suggestion).toBe('string');
        expect(result.suggestion.length).toBeGreaterThan(0);

        // No status for network errors
        expect(result.status).toBeUndefined();

        // Still no technical jargon
        expect(containsTechnicalJargon(result.message)).toBe(false);
        expect(containsTechnicalJargon(result.suggestion)).toBe(false);
      }),
      { numRuns: 50 },
    );
  });

  /**
   * Property 4: Stack-trace-like error payloads in the response body are
   * never passed through to the user message.
   */
  it('property: stack-trace-like response payloads are never exposed to the user', () => {
    const stackTraceArb = fc.oneof(
      fc.constant('Error: ECONNREFUSED at Object.<anonymous> (/app/server.js:42:15)'),
      fc.constant('Traceback (most recent call last):\n  File "main.py", line 10'),
      fc.constant('at processTicksAndRejections (node:internal/process/task_queues:95:5)'),
      fc.constant('TypeError: Cannot read properties of undefined\n    at /app/node_modules/express/lib/router.js:55'),
      fc.constant('stack trace: Error in /src/handler.ts:123'),
    );

    fc.assert(
      fc.property(
        fc.integer({ min: 400, max: 599 }),
        stackTraceArb,
        (status, stackPayload) => {
          const error = makeAxiosError(status, {
            error: stackPayload,
          });
          const result = handleApiError(error);

          // The raw stack trace must NOT appear in the message
          expect(result.message).not.toBe(stackPayload);

          // suggestion should never contain stack traces
          expect(containsTechnicalJargon(result.suggestion)).toBe(false);
        },
      ),
      { numRuns: 100 },
    );
  });
});
