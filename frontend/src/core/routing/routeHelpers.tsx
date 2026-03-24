/**
 * Route helper components and builders.
 *
 * Separated from router creation to allow Vite Fast Refresh
 * on component-only files.
 *
 * RootLayout wraps ALL routes with AuthProvider, IdleTimeoutProvider,
 * and NotificationProvider so that every route component (including
 * LoginPage) can access these contexts. This is necessary because
 * createBrowserRouter renders route elements in its own React tree,
 * separate from the component tree in App.tsx.
 */

import { Suspense, lazy } from 'react';
import { Navigate, Outlet, type RouteObject } from 'react-router-dom';
import { AuthGuard } from '@/core/auth/AuthGuard';
import { AuthProvider } from '@/core/auth/AuthContext';
import { AppShell } from '@/layout/AppShell';
import { ModuleRegistry } from './ModuleRegistry';
import { NotificationProvider } from '@/shared/components/Notification';
import { IdleTimeoutProvider } from '@/shared/components/IdleTimeoutProvider/IdleTimeoutProvider';
import { usePageTracking } from '@/core/monitoring/usePageTracking';
import { CircularProgress, Box } from '@mui/material';

// Lazy-loaded pages
export const LoginPage = lazy(() => import('@/core/auth/LoginPage'));

/** Shared suspense fallback */
export function PageLoader() {
  return (
    <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
      <CircularProgress />
    </Box>
  );
}

/**
 * RootLayout — provides AuthProvider, IdleTimeoutProvider, and
 * NotificationProvider to every route rendered by the router.
 */
export function RootLayout() {
  usePageTracking();

  return (
    <AuthProvider>
      <IdleTimeoutProvider>
        <NotificationProvider>
          <Outlet />
        </NotificationProvider>
      </IdleTimeoutProvider>
    </AuthProvider>
  );
}

/** Wrap a lazy component in Suspense + AuthGuard */
export function protectedLazy(
  LazyComponent: React.LazyExoticComponent<React.ComponentType>,
  allowedRoles?: string[],
) {
  return (
    <AuthGuard allowedRoles={allowedRoles}>
      <Suspense fallback={<PageLoader />}>
        <LazyComponent />
      </Suspense>
    </AuthGuard>
  );
}

/** Build child routes from enabled modules in the registry */
export function buildModuleRoutes(): RouteObject[] {
  const routes: RouteObject[] = [];

  for (const mod of ModuleRegistry.getEnabled()) {
    const children: RouteObject[] = mod.routes.map((r) => ({
      path: r.path || undefined,
      index: r.path === '' ? true : undefined,
      element: protectedLazy(r.component, mod.allowedRoles.length ? mod.allowedRoles : undefined),
    }));

    routes.push({
      path: `${mod.nav.path}/*`,
      children,
    });
  }

  return routes;
}

/** Build the full route config array */
export function buildRouteObjects(): RouteObject[] {
  return [
    {
      // Root layout provides auth + notification context to ALL routes
      element: <RootLayout />,
      children: [
        {
          path: '/login',
          element: (
            <Suspense fallback={<PageLoader />}>
              <LoginPage />
            </Suspense>
          ),
        },
        {
          element: (
            <AuthGuard>
              <AppShell />
            </AuthGuard>
          ),
          children: [
            { index: true, element: <Navigate to="/bioprocess" replace /> },
            ...buildModuleRoutes(),
            { path: '*', element: <Navigate to="/" replace /> },
          ],
        },
      ],
    },
  ];
}
