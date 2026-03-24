/**
 * Axios-based API client with JWT auth interceptors and token refresh.
 *
 * - Injects Bearer token from in-memory store on every request.
 * - On 401, attempts a single token refresh then retries the original request.
 * - On refresh failure, clears auth state and redirects to /login.
 */

import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from 'axios';
import type { ApiResponse, TokenResponse } from '@/types';
import { performanceTracker } from '@/core/monitoring/performanceTracker';

// ---------------------------------------------------------------------------
// In-memory token store (NOT localStorage – per requirement 17.4 / 26.1)
// ---------------------------------------------------------------------------
let accessToken: string | null = null;
let refreshToken: string | null = null;
let isRefreshing = false;
let refreshSubscribers: Array<(token: string) => void> = [];

export function setTokens(access: string, refresh: string): void {
  accessToken = access;
  refreshToken = refresh;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function clearTokens(): void {
  accessToken = null;
  refreshToken = null;
}

function onTokenRefreshed(token: string): void {
  refreshSubscribers.forEach((cb) => cb(token));
  refreshSubscribers = [];
}

function addRefreshSubscriber(cb: (token: string) => void): void {
  refreshSubscribers.push(cb);
}

// ---------------------------------------------------------------------------
// CSRF helper — read the double-submit cookie value
// ---------------------------------------------------------------------------
function getCsrfToken(): string | null {
  const match = document.cookie.match(new RegExp('(?:^|; )csrf_token=([^;]*)'));
  return match ? decodeURIComponent(match[1]) : null;
}

// Methods that require a CSRF token header.
const STATE_CHANGING_METHODS = new Set(['post', 'put', 'delete', 'patch']);

// ---------------------------------------------------------------------------
// Axios instance
// ---------------------------------------------------------------------------
const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '';

const apiClient: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 30_000,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,
});

// -- Request interceptor: attach JWT + CSRF token + perf timestamp --
apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  // Attach CSRF token for state-changing requests
  const method = (config.method ?? '').toLowerCase();
  if (STATE_CHANGING_METHODS.has(method)) {
    const csrfToken = getCsrfToken();
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken;
    }
  }
  // Stamp request start time for performance tracking (Req 29.3)
  (config as InternalAxiosRequestConfig & { _startTime?: number })._startTime = performance.now();
  return config;
});

// -- Response interceptor: track API response time (Req 29.3) --
apiClient.interceptors.response.use(
  (response) => {
    const config = response.config as InternalAxiosRequestConfig & { _startTime?: number };
    if (config._startTime) {
      const duration = performance.now() - config._startTime;
      performanceTracker.trackApiCall(
        config.url ?? '',
        config.method ?? 'GET',
        duration,
        response.status,
      );
    }
    return response;
  },
  (error) => {
    const config = error?.config as (InternalAxiosRequestConfig & { _startTime?: number }) | undefined;
    if (config?._startTime) {
      const duration = performance.now() - config._startTime;
      performanceTracker.trackApiCall(
        config.url ?? '',
        config.method ?? 'GET',
        duration,
        error?.response?.status ?? 0,
      );
    }
    return Promise.reject(error);
  },
);

// -- Response interceptor: handle 401 + token refresh --
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    if (error.response?.status === 401 && !originalRequest._retry && refreshToken) {
      if (isRefreshing) {
        // Another refresh is in-flight – queue this request
        return new Promise((resolve) => {
          addRefreshSubscriber((newToken: string) => {
            originalRequest.headers.Authorization = `Bearer ${newToken}`;
            resolve(apiClient(originalRequest));
          });
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const { data } = await axios.post<ApiResponse<TokenResponse>>(
          `${BASE_URL}/api/v1/auth/refresh`,
          { refresh_token: refreshToken },
        );

        if (data.success && data.data) {
          setTokens(data.data.access_token, data.data.refresh_token);
          onTokenRefreshed(data.data.access_token);
          originalRequest.headers.Authorization = `Bearer ${data.data.access_token}`;
          return apiClient(originalRequest);
        }
      } catch {
        // Refresh failed – force re-login
      } finally {
        isRefreshing = false;
      }

      clearTokens();
      window.location.href = '/login';
    }

    return Promise.reject(error);
  },
);

export default apiClient;
