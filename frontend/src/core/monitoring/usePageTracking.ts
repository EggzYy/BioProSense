/**
 * Hook that tracks page views on route changes.
 *
 * Uses react-router-dom's useLocation() to detect navigation and
 * calls analytics.trackPageView() for each new pathname.
 *
 * Should be used in the RootLayout component.
 *
 * Req 29.5
 */

import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { analytics } from './analytics';

export function usePageTracking(): void {
  const location = useLocation();

  useEffect(() => {
    analytics.trackPageView(location.pathname);
  }, [location.pathname]);
}
