/**
 * AuthContext & AuthProvider
 *
 * - JWT token stored in memory (React state), NOT localStorage (Req 17.4, 26.1)
 * - User info persisted to sessionStorage for page-refresh survival
 * - Provides login, logout, token refresh
 */

import {
  createContext,
  useState,
  useCallback,
  useEffect,
  type ReactNode,
} from 'react';
import type { UserInfo } from '@/types';
import * as authApi from '@/core/api/endpoints/auth';
import { clearTokens, getAccessToken } from '@/core/api/client';

// ---------------------------------------------------------------------------
// Context shape
// ---------------------------------------------------------------------------

export interface AuthContextValue {
  user: UserInfo | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshToken: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

// ---------------------------------------------------------------------------
// Session-storage helpers
// ---------------------------------------------------------------------------

const USER_STORAGE_KEY = 'bioprosense_user';

function persistUser(user: UserInfo): void {
  try {
    sessionStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
  } catch {
    // Silently ignore quota / private-browsing errors
  }
}

function loadPersistedUser(): UserInfo | null {
  try {
    const raw = sessionStorage.getItem(USER_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as UserInfo) : null;
  } catch {
    return null;
  }
}

function clearPersistedUser(): void {
  try {
    sessionStorage.removeItem(USER_STORAGE_KEY);
  } catch {
    // ignore
  }
}

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(() => {
    // Only restore persisted user if we still have an in-memory token.
    // After a full page reload the JWT is lost (stored in memory only),
    // so we must force re-login rather than pretending we're authenticated.
    const persisted = loadPersistedUser();
    if (persisted && !getAccessToken()) {
      clearPersistedUser();
      return null;
    }
    return persisted;
  });
  const [isLoading, setIsLoading] = useState(false);

  // Keep sessionStorage in sync whenever user changes
  useEffect(() => {
    if (user) {
      persistUser(user);
    } else {
      clearPersistedUser();
    }
  }, [user]);

  const login = useCallback(async (username: string, password: string) => {
    setIsLoading(true);
    try {
      await authApi.login(username, password);
      const userInfo = await authApi.getCurrentUser();
      setUser(userInfo);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    setIsLoading(true);
    try {
      await authApi.logout();
    } finally {
      setUser(null);
      clearTokens();
      clearPersistedUser();
      setIsLoading(false);
    }
  }, []);

  const refreshToken = useCallback(async () => {
    try {
      // The API client interceptor handles the actual token refresh.
      // This explicit method lets components trigger a refresh + re-fetch user.
      const userInfo = await authApi.getCurrentUser();
      setUser(userInfo);
    } catch {
      // Refresh failed — clear auth state
      setUser(null);
      clearTokens();
      clearPersistedUser();
    }
  }, []);

  const value: AuthContextValue = {
    user,
    isAuthenticated: user !== null,
    isLoading,
    login,
    logout,
    refreshToken,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
