/**
 * Browser zoom E2E tests.
 *
 * Simulates zoom by reducing the viewport size — a 960×540 viewport on a
 * 1920×1080 monitor is equivalent to 200% browser zoom.
 *
 * Validates:
 *  - Req 18.9: Layout works at 200% zoom without breaking
 *  - Req 18.10: No horizontal scrolling on any supported screen size
 */

import { test, expect } from '@playwright/test';

/** Viewport presets simulating different zoom levels on a 1920×1080 screen. */
const ZOOM_VIEWPORTS = [
  { label: '100% (1920×1080)', width: 1920, height: 1080 },
  { label: '150% (1280×720)', width: 1280, height: 720 },
  { label: '200% (960×540)', width: 960, height: 540 },
] as const;

for (const vp of ZOOM_VIEWPORTS) {
  test.describe(`Zoom: ${vp.label}`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    test('no horizontal scrollbar appears', async ({ page }) => {
      await page.goto('/');
      await page.waitForLoadState('networkidle');

      const hasHorizontalScroll = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );

      expect(hasHorizontalScroll).toBe(false);
    });

    test('page content is visible and fits viewport', async ({ page }) => {
      // The app redirects unauthenticated users to /login, so we verify
      // that whatever page renders (login or app shell) fits the viewport.
      await page.goto('/');
      await page.waitForLoadState('networkidle');

      const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
      const viewportWidth = await page.evaluate(() => window.innerWidth);

      expect(bodyWidth).toBeLessThanOrEqual(viewportWidth);
    });
  });
}

/* Sidebar collapses below MUI md breakpoint (900px). */
test.describe('Sidebar collapses below md breakpoint (800px)', () => {
  test.use({ viewport: { width: 800, height: 600 } });

  test('permanent sidebar drawer is not rendered', async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    // Below md (900px), the permanent (docked) drawer should not exist.
    const permanentDrawer = page.locator('.MuiDrawer-docked');
    await expect(permanentDrawer).toHaveCount(0);
  });

  test('no horizontal scrollbar at 800px', async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    const hasHorizontalScroll = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );

    expect(hasHorizontalScroll).toBe(false);
  });
});

/* Tablet viewport — common zoom-equivalent scenario. */
test.describe('Tablet viewport (768×1024)', () => {
  test.use({ viewport: { width: 768, height: 1024 } });

  test('no horizontal scrollbar on tablet', async ({ page }) => {
    await page.goto('/');
    await page.waitForLoadState('networkidle');

    const hasHorizontalScroll = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );

    expect(hasHorizontalScroll).toBe(false);
  });
});
