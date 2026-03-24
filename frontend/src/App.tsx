/**
 * App — root component.
 *
 * ThemeProvider, CssBaseline, ErrorBoundary, and QueryClientProvider live here
 * because they don't need router context.
 *
 * AuthProvider, IdleTimeoutProvider, and NotificationProvider are placed inside
 * the router tree (via RootLayout in routeHelpers.tsx) so that route components
 * rendered by createBrowserRouter can access them.
 *
 * Req 29.1
 */

import { CssBaseline } from '@mui/material';
import { ThemeProvider } from '@mui/material/styles';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from 'react-router-dom';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary';
import BrowserWarning from '@/core/compatibility/BrowserWarning';
import theme from '@/core/theme/theme';
import { router } from '@/core/routing/routes';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      gcTime: 5 * 60_000, // 5 min default garbage collection (Req 20.6)
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <BrowserWarning />
      <ErrorBoundary>
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </ErrorBoundary>
    </ThemeProvider>
  );
}
