/**
 * Integration tests for the authentication flow.
 *
 * Uses MSW to intercept real API calls through the full pipeline:
 * AuthProvider → auth endpoints → API client (Axios) → MSW mock server.
 *
 * Tests login, logout, token refresh, and error handling through
 * the actual AuthContext and API client code.
 *
 * Validates: Requirements 17.1-17.12, 24.5
 */

import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, beforeAll, afterAll, afterEach } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import { server } from '@/mocks/server';
import { AuthProvider } from '@/core/auth/AuthContext';
import { useAuth } from '@/core/auth/useAuth';
import { clearTokens } from '@/core/api/client';
import type { ApiResponse } from '@/types';
import { mockTokenResponse } from '@/mocks/data';

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
afterEach(() => {
  server.resetHandlers();
  clearTokens();
  sessionStorage.clear();
});
afterAll(() => server.close());

/** Test component that exposes auth state for assertions. */
function AuthTestHarness() {
  const { user, isAuthenticated, isLoading, login, logout } = useAuth();

  return (
    <div>
      <div data-testid="auth-status">
        {isLoading ? 'loading' : isAuthenticated ? 'authenticated' : 'unauthenticated'}
      </div>
      {user && <div data-testid="username">{user.username}</div>}
      {user && <div data-testid="roles">{user.roles.join(',')}</div>}
      <button onClick={() => login('testuser', 'password123').catch(() => {})}>Login</button>
      <button onClick={() => logout().catch(() => {})}>Logout</button>
    </div>
  );
}

function renderAuth() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <AuthTestHarness />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('Auth flow — MSW integration', () => {
  it('starts unauthenticated', () => {
    renderAuth();
    expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
  });

  it('logs in successfully through the real API client', async () => {
    // Default handlers from server already handle login + /me
    const user = userEvent.setup();
    renderAuth();

    await user.click(screen.getByRole('button', { name: /login/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('authenticated');
    });
    expect(screen.getByTestId('username')).toHaveTextContent('testuser');
    expect(screen.getByTestId('roles')).toHaveTextContent('analyst,admin');
  });

  it('handles login failure (401) gracefully', async () => {
    server.use(
      http.post('*/api/v1/auth/login', () =>
        HttpResponse.json(
          { success: false, error: 'Invalid credentials' } satisfies ApiResponse,
          { status: 401 },
        ),
      ),
      // The Axios 401 interceptor will try to refresh — make that fail too
      http.post('*/api/v1/auth/refresh', () =>
        HttpResponse.json(
          { success: false, error: 'No refresh token' } satisfies ApiResponse,
          { status: 401 },
        ),
      ),
    );

    const user = userEvent.setup();
    renderAuth();

    await user.click(screen.getByRole('button', { name: /login/i }));

    // Should remain unauthenticated
    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
    });
  });

  it('handles login network error', async () => {
    server.use(
      http.post('*/api/v1/auth/login', () => HttpResponse.error()),
    );

    const user = userEvent.setup();
    renderAuth();

    await user.click(screen.getByRole('button', { name: /login/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
    });
  });

  it('logs out and clears auth state', async () => {
    const user = userEvent.setup();
    renderAuth();

    // Login first
    await user.click(screen.getByRole('button', { name: /login/i }));
    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('authenticated');
    });

    // Logout
    await user.click(screen.getByRole('button', { name: /logout/i }));
    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
    });
    expect(screen.queryByTestId('username')).not.toBeInTheDocument();
  });

  it('handles /me endpoint failure after successful login token exchange', async () => {
    server.use(
      http.post('*/api/v1/auth/login', () =>
        HttpResponse.json({
          success: true,
          data: mockTokenResponse,
        } satisfies ApiResponse),
      ),
      http.get('*/api/v1/auth/me', () =>
        HttpResponse.json(
          { success: false, error: 'User not found' } satisfies ApiResponse,
          { status: 404 },
        ),
      ),
    );

    const user = userEvent.setup();
    renderAuth();

    await user.click(screen.getByRole('button', { name: /login/i }));

    // Should remain unauthenticated since /me failed
    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
    });
  });

  it('handles server error (500) on login', async () => {
    server.use(
      http.post('*/api/v1/auth/login', () =>
        HttpResponse.json(
          { success: false, error: 'Internal server error' } satisfies ApiResponse,
          { status: 500 },
        ),
      ),
    );

    const user = userEvent.setup();
    renderAuth();

    await user.click(screen.getByRole('button', { name: /login/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('unauthenticated');
    });
  });
});
