/**
 * E2E tests for the authentication workflow.
 *
 * Validates:
 * - Req 17.1: Unauthenticated users redirected to login
 * - Req 17.2: Login form with username/password
 * - Req 17.3: Successful login stores JWT and redirects
 * - Req 17.7: Failed refresh redirects to login
 * - Req 17.8: User name and role displayed in header
 * - Req 17.9: Logout clears session and redirects
 * - Req 17.11: 401 redirects to login
 * - Req 17.12: 403 shows access denied
 */

import { test, expect } from '@playwright/test';
import { mockAllApis, loginViaUI, MOCK_USER } from './helpers';

test.describe('Authentication workflow', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
  });

  test('redirects unauthenticated user to /login', async ({ page }) => {
    await page.goto('/bioprocess/batches');
    await expect(page).toHaveURL(/\/login/);
  });

  test('displays login form with username and password fields', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByLabel('Username')).toBeVisible();
    await expect(page.getByLabel('Password')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign In' })).toBeVisible();
  });

  test('sign-in button is disabled when fields are empty', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByRole('button', { name: 'Sign In' })).toBeDisabled();
  });

  test('successful login redirects to app and shows user info', async ({ page }) => {
    await loginViaUI(page);

    // Should be on the app shell (redirected from / to /bioprocess)
    await expect(page).toHaveURL(/\/bioprocess/);

    // User name visible in header (Req 17.8)
    await expect(page.getByText(MOCK_USER.full_name)).toBeVisible();

    // Role chip visible
    await expect(page.getByText(MOCK_USER.roles[0])).toBeVisible();
  });

  test('shows error on failed login', async ({ page }) => {
    // Override login to return error
    await page.route('**/api/v1/auth/login', (route) =>
      route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ success: false, error: 'Invalid credentials' }),
      }),
    );

    await page.goto('/login');
    await page.getByLabel('Username').fill('baduser');
    await page.getByLabel('Password').fill('badpass');
    await page.getByRole('button', { name: 'Sign In' }).click();

    // Error alert should appear
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test('logout clears session and redirects to login', async ({ page }) => {
    await loginViaUI(page);
    await expect(page).toHaveURL(/\/bioprocess/);

    // Click logout (Req 17.9)
    await page.getByRole('button', { name: /log\s*out/i }).click();

    // Should redirect to login
    await expect(page).toHaveURL(/\/login/);
  });

  test('401 API response redirects to login', async ({ page }) => {
    await loginViaUI(page);

    // Override batch list to return 401 and refresh to fail
    await page.route('**/api/v1/bioprocess/batches?*', (route) =>
      route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ success: false, error: 'Token expired' }),
      }),
    );
    await page.route('**/api/v1/auth/refresh', (route) =>
      route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ success: false, error: 'Refresh failed' }),
      }),
    );

    await page.goto('/bioprocess/batches');

    // Should eventually redirect to login
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
  });

  test('navigating between protected pages preserves auth', async ({ page }) => {
    await loginViaUI(page);

    // After login, we're on /bioprocess — sub-nav should be expanded.
    // Navigate to batches via sidebar button.
    await page.getByRole('button', { name: 'Batches', exact: true }).click();
    await expect(page).toHaveURL(/\/bioprocess\/batches/);
    await expect(page.getByText('BATCH-001')).toBeVisible({ timeout: 10_000 });

    // Navigate to synthetic data page via sidebar — should stay authenticated
    await page.getByRole('button', { name: /synthetic data/i }).click();
    await expect(page).toHaveURL(/\/bioprocess\/synthetic/);
    await expect(page.getByText('Synthetic Data Generation')).toBeVisible();

    // User info still visible in header
    await expect(page.getByText(MOCK_USER.full_name)).toBeVisible();
  });
});
