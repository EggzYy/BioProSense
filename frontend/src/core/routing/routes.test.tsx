import { describe, it, expect } from 'vitest';
import { router } from './routes';

/**
 * Helper: the route tree uses a pathless RootLayout wrapper at the top level.
 * All meaningful routes (login, app shell) are nested inside its children.
 */
function getRootLayoutChildren() {
  // RootLayout is the first (and only) top-level route — it has no path, just an element.
  const rootLayout = router.routes[0];
  return rootLayout?.children ?? [];
}

describe('routes', () => {
  it('exports a router object', () => {
    expect(router).toBeDefined();
    expect(router.routes).toBeDefined();
  });

  it('has a /login route', () => {
    const children = getRootLayoutChildren();
    const loginRoute = children.find((r) => r.path === '/login');
    expect(loginRoute).toBeDefined();
  });

  it('has a root layout route with children', () => {
    const rootLayout = router.routes[0];
    expect(rootLayout).toBeDefined();
    expect(rootLayout.children).toBeDefined();
    expect(rootLayout.children!.length).toBeGreaterThan(0);
  });

  it('root layout children include an index redirect', () => {
    const children = getRootLayoutChildren();
    // The index redirect lives inside the AuthGuard/AppShell child
    const appShell = children.find((r) => !r.path && r.children);
    const indexRoute = appShell?.children?.find((c) => c.index === true);
    expect(indexRoute).toBeDefined();
  });

  it('root layout children include bioprocess module routes', () => {
    const children = getRootLayoutChildren();
    // Bioprocess routes are nested inside the AppShell child
    const appShell = children.find((r) => !r.path && r.children);
    const bioprocessRoute = appShell?.children?.find(
      (c) => typeof c.path === 'string' && c.path.includes('bioprocess'),
    );
    expect(bioprocessRoute).toBeDefined();
  });
});
