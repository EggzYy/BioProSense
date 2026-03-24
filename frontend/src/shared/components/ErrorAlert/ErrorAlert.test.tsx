import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { AxiosError, AxiosHeaders } from 'axios';
import { ErrorAlert, ApiErrorAlert } from './index';
import type { AppError } from '@/core/api/errorHandler';
import type { ApiResponse } from '@/types';

describe('ErrorAlert', () => {
  it('renders the error message', () => {
    render(<ErrorAlert message="Something went wrong" />);
    expect(screen.getByText('Something went wrong')).toBeInTheDocument();
  });

  it('renders a title when provided', () => {
    render(<ErrorAlert message="Details here" title="Error" />);
    expect(screen.getByText('Error')).toBeInTheDocument();
  });

  it('calls onRetry when retry button is clicked', async () => {
    const onRetry = vi.fn();
    render(<ErrorAlert message="fail" onRetry={onRetry} />);
    await userEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it('calls onDismiss when close button is clicked', async () => {
    const onDismiss = vi.fn();
    render(<ErrorAlert message="fail" onDismiss={onDismiss} />);
    await userEvent.click(screen.getByRole('button', { name: /close/i }));
    expect(onDismiss).toHaveBeenCalledOnce();
  });

  it('does not render retry button when onRetry is not provided', () => {
    render(<ErrorAlert message="fail" />);
    expect(screen.queryByRole('button', { name: /retry/i })).not.toBeInTheDocument();
  });

  // --- AppError integration ---

  it('renders appError message and suggestion', () => {
    const appError: AppError = {
      message: 'Your session has expired.',
      suggestion: 'Please log in again to continue.',
      status: 401,
    };
    render(<ErrorAlert appError={appError} />);
    expect(screen.getByText('Your session has expired.')).toBeInTheDocument();
    expect(screen.getByText('Please log in again to continue.')).toBeInTheDocument();
  });

  it('renders field-level validation errors for 422 responses', () => {
    const appError: AppError = {
      message: 'Some fields contain invalid values.',
      suggestion: 'Correct the highlighted fields and try again.',
      status: 422,
      fieldErrors: {
        product: ['Field required'],
        scale_liters: ['Value must be greater than 0'],
      },
    };
    render(<ErrorAlert appError={appError} />);
    expect(screen.getByText('product: Field required')).toBeInTheDocument();
    expect(screen.getByText('scale_liters: Value must be greater than 0')).toBeInTheDocument();
  });

  it('renders _root field errors without field prefix', () => {
    const appError: AppError = {
      message: 'Some fields contain invalid values.',
      suggestion: 'Correct the highlighted fields and try again.',
      status: 422,
      fieldErrors: {
        _root: ['Request body is malformed'],
      },
    };
    render(<ErrorAlert appError={appError} />);
    expect(screen.getByText('Request body is malformed')).toBeInTheDocument();
  });

  it('appError takes precedence over message prop', () => {
    const appError: AppError = {
      message: 'Access denied.',
      suggestion: 'You do not have permission to perform this action. Contact your administrator if you believe this is an error.',
      status: 403,
    };
    render(<ErrorAlert message="ignored message" appError={appError} />);
    expect(screen.getByText('Access denied.')).toBeInTheDocument();
    expect(screen.queryByText('ignored message')).not.toBeInTheDocument();
  });

  it('falls back to safe default when message is empty', () => {
    render(<ErrorAlert message="" />);
    expect(screen.getByText('An unexpected error occurred.')).toBeInTheDocument();
  });

  it('never renders raw error objects', () => {
    // Passing a non-string value should be caught by safeMessage
    render(<ErrorAlert message={undefined as unknown as string} />);
    expect(screen.getByText('An unexpected error occurred.')).toBeInTheDocument();
  });
});

describe('ApiErrorAlert', () => {
  function makeAxiosError(status: number, data?: Partial<ApiResponse>): AxiosError<ApiResponse> {
    const headers = new AxiosHeaders();
    const error = new AxiosError<ApiResponse>(
      'Request failed',
      AxiosError.ERR_BAD_RESPONSE,
      undefined,
      undefined,
      {
        status,
        statusText: 'Error',
        headers,
        config: { headers },
        data: { success: false, ...data } as ApiResponse,
      },
    );
    return error;
  }

  it('maps a 500 error to user-friendly message with suggestion', () => {
    const error = makeAxiosError(500);
    render(<ApiErrorAlert error={error} />);
    expect(screen.getByText('An unexpected server error occurred.')).toBeInTheDocument();
    expect(
      screen.getByText('Please try again later. If the problem persists, contact support.'),
    ).toBeInTheDocument();
  });

  it('maps a 404 error correctly', () => {
    const error = makeAxiosError(404);
    render(<ApiErrorAlert error={error} />);
    expect(screen.getByText('Resource not found.')).toBeInTheDocument();
  });

  it('maps a 503 error correctly', () => {
    const error = makeAxiosError(503);
    render(<ApiErrorAlert error={error} />);
    expect(screen.getByText('Service temporarily unavailable.')).toBeInTheDocument();
  });

  it('maps a network error (no response) correctly', () => {
    const error = new AxiosError<ApiResponse>('Network Error', AxiosError.ERR_NETWORK);
    render(<ApiErrorAlert error={error} />);
    expect(screen.getByText('Unable to reach the server.')).toBeInTheDocument();
    expect(screen.getByText('Check your network connection and try again.')).toBeInTheDocument();
  });

  it('passes onRetry and onDismiss through', async () => {
    const onRetry = vi.fn();
    const onDismiss = vi.fn();
    const error = makeAxiosError(500);
    render(<ApiErrorAlert error={error} onRetry={onRetry} onDismiss={onDismiss} />);
    await userEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});
