/** Auth API endpoint functions. */

import apiClient, { setTokens, clearTokens } from '@/core/api/client';
import type { ApiResponse, TokenResponse, UserInfo } from '@/types';

export async function login(username: string, password: string): Promise<TokenResponse> {
  // Backend uses OAuth2 password bearer form encoding
  const form = new URLSearchParams();
  form.append('username', username);
  form.append('password', password);

  const { data } = await apiClient.post<ApiResponse<TokenResponse>>('/api/v1/auth/login', form, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  });

  if (data.success && data.data) {
    setTokens(data.data.access_token, data.data.refresh_token);
    return data.data;
  }
  throw new Error(data.error ?? 'Login failed');
}

export async function logout(): Promise<void> {
  try {
    await apiClient.post('/api/v1/auth/logout');
  } finally {
    clearTokens();
  }
}

export async function refreshAccessToken(refreshTok: string): Promise<TokenResponse> {
  const { data } = await apiClient.post<ApiResponse<TokenResponse>>('/api/v1/auth/refresh', {
    refresh_token: refreshTok,
  });

  if (data.success && data.data) {
    setTokens(data.data.access_token, data.data.refresh_token);
    return data.data;
  }
  throw new Error(data.error ?? 'Token refresh failed');
}

export async function getCurrentUser(): Promise<UserInfo> {
  const { data } = await apiClient.get<ApiResponse<UserInfo>>('/api/v1/auth/me');
  if (data.success && data.data) return data.data;
  throw new Error(data.error ?? 'Failed to fetch user info');
}
