/**
 * Shared MSW server instance for integration tests.
 *
 * Import this in any test file that needs the full API mock layer.
 * The server is pre-configured with all default handlers from handlers.ts.
 *
 * Usage:
 *   import { server } from '@/mocks/server';
 *   beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }));
 *   afterEach(() => server.resetHandlers());
 *   afterAll(() => server.close());
 */

import { setupServer } from 'msw/node';
import { handlers } from './handlers';

export const server = setupServer(...handlers);
