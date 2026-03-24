/**
 * Integration tests for the API client error handling pipeline.
 *
 * Tests the full Axios client → interceptors → errorHandler flow
 * using MSW to simulate various HTTP error responses.
 *
 * Validates: Requirements 19.1-19.6, 22.9, 24.5
 */

import { describe, it, expect, beforeAll, afterAll, afterEach } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/server';
import apiClient from '@/core/api/client';
import { handleApiError, type AppError } from '@/core/api/errorHandler';
import type { AxiosError } from 'axios';
import type { ApiResponse } from '@/types';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

async function expectApiError(
  fn: () => Promise<unknown>,
  expectedStatus: number | undefined,
  messageFragment: string,
): Promise<AppError> {
  try {
    await fn();
    throw new Error('Expected request to fail');
  } catch (err: unknown) {
    const appError = handleApiError(err as AxiosError<ApiResponse>);
    if (expectedStatus !== undefined) {
      expect(appError.status).toBe(expectedStatus);
    }
    expect(appError.message.toLowerCase()).toContain(messageFragment.toLowerCase());
    return appError;
  }
}

describe('API client error handling — MSW integration', () => {
  it('maps 400 Bad Request to user-friendly message', async () => {
    server.use(
      http.get('*/api/v1/test/400', () =>
        HttpResponse.json(
          { success: false, error: 'Invalid batch_id format' } satisfies ApiResponse,
          { status: 400 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/400'),
      400,
      'invalid',
    );
  });

  it('maps 401 Unauthorized to session expired message', async () => {
    server.use(
      http.get('*/api/v1/test/401', () =>
        HttpResponse.json(
          { success: false, error: 'Token expired' } satisfies ApiResponse,
          { status: 401 },
        ),
      ),
      // Also fail the refresh attempt so the interceptor doesn't retry
      http.post('*/api/v1/auth/refresh', () =>
        HttpResponse.json(
          { success: false, error: 'Refresh failed' } satisfies ApiResponse,
          { status: 401 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/401'),
      401,
      'session',
    );
  });

  it('maps 403 Forbidden to permission denied message', async () => {
    server.use(
      http.delete('*/api/v1/test/403', () =>
        HttpResponse.json(
          { success: false, error: 'Admin role required' } satisfies ApiResponse,
          { status: 403 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.delete('/api/v1/test/403'),
      403,
      'access denied',
    );
  });

  it('maps 404 Not Found to resource not found message', async () => {
    server.use(
      http.get('*/api/v1/test/404', () =>
        HttpResponse.json(
          { success: false, error: 'Batch not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/404'),
      404,
      'not found',
    );
  });

  it('maps 422 Validation Error with field-level details', async () => {
    server.use(
      http.post('*/api/v1/test/422', () =>
        HttpResponse.json(
          {
            success: false,
            error: 'Validation failed',
            detail: [
              { loc: ['body', 'scale_liters'], msg: 'Value must be > 0', type: 'value_error' },
              { loc: ['body', 'duration_days'], msg: 'Must be between 1 and 30', type: 'value_error' },
            ],
          },
          { status: 422 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.post('/api/v1/test/422', {}),
      422,
      'invalid',
    );
  });

  it('maps 500 Internal Server Error to generic message', async () => {
    server.use(
      http.get('*/api/v1/test/500', () =>
        HttpResponse.json(
          { success: false, error: 'Unexpected database error' } satisfies ApiResponse,
          { status: 500 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/500'),
      500,
      'server',
    );
  });

  it('maps 503 Service Unavailable to retry message', async () => {
    server.use(
      http.get('*/api/v1/test/503', () =>
        HttpResponse.json(
          { success: false, error: 'Database maintenance' } satisfies ApiResponse,
          { status: 503 },
        ),
      ),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/503'),
      503,
      'unavailable',
    );
  });

  it('handles network errors (no response)', async () => {
    server.use(
      http.get('*/api/v1/test/network', () => HttpResponse.error()),
    );

    await expectApiError(
      () => apiClient.get('/api/v1/test/network'),
      undefined,
      'server',
    );
  });

  it('preserves the standard API envelope on successful responses', async () => {
    server.use(
      http.get('*/api/v1/test/success', () =>
        HttpResponse.json({
          success: true,
          data: { message: 'ok' },
        } satisfies ApiResponse),
      ),
    );

    const response = await apiClient.get('/api/v1/test/success');
    expect(response.data.success).toBe(true);
    expect(response.data.data).toEqual({ message: 'ok' });
  });
});
