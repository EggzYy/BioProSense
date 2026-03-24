/**
 * Router instance for the BioProSense frontend.
 *
 * Route definitions and helper components live in routeHelpers.tsx
 * so that Vite Fast Refresh works correctly (this file has no
 * React component exports).
 *
 * Req 10.5, 10.6, 27.3
 */

import { createBrowserRouter } from 'react-router-dom';
import { buildRouteObjects } from './routeHelpers';

export const router = createBrowserRouter(buildRouteObjects());
