/**
 * E2E tests for the report management workflow.
 *
 * Validates:
 * - Req 15.1: Paginated report list with filters
 * - Req 15.2: "Generate Report" button for analyst/admin
 * - Req 15.3: Report generation form
 * - Req 15.5: "Download PDF" for completed reports
 * - Req 15.6: "Sign Report" for approver on completed reports
 * - Req 15.7: Electronic signature form
 * - Req 15.10: "Signed" badge on signed reports
 * - Req 15.11: Role-based action visibility
 */

import { test, expect } from '@playwright/test';
import { mockAllApis, loginViaUI, navigateVia, MOCK_READER_USER, MOCK_TOKEN } from './helpers';

test.describe('Report management workflow', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
    await loginViaUI(page);
    await navigateVia(page, '/bioprocess/reports');
    await expect(page).toHaveURL(/\/bioprocess\/reports/);
  });

  test('navigates to reports page and displays report list', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'Reports' })).toBeVisible();

    // Report IDs visible
    await expect(page.getByText('RPT-001')).toBeVisible();
    await expect(page.getByText('RPT-002')).toBeVisible();
    await expect(page.getByText('RPT-003')).toBeVisible();
  });

  test('displays report filters', async ({ page }) => {
    await expect(page.getByLabel(/batch id/i)).toBeVisible();
    await expect(page.getByLabel(/report type/i)).toBeVisible();
    await expect(page.getByLabel(/status/i)).toBeVisible();
  });

  test('Generate Report button opens dialog', async ({ page }) => {
    await page.getByRole('button', { name: /generate report/i }).click();

    // Dialog should appear
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByText('Generate Report').nth(1)).toBeVisible();

    // Form fields in dialog
    await expect(page.getByLabel(/batch id/i).last()).toBeVisible();
    await expect(page.getByLabel(/report type/i).last()).toBeVisible();
  });

  test('submits report generation and closes dialog', async ({ page }) => {
    await page.getByRole('button', { name: /generate report/i }).click();

    // Fill in batch ID in the dialog
    const dialogBatchField = page.getByRole('dialog').getByPlaceholder(/batch-001/i);
    await dialogBatchField.fill('BATCH-001');

    // Click Generate in dialog
    await page.getByRole('dialog').getByRole('button', { name: /^generate$/i }).click();

    // Dialog should close on success
    await expect(page.getByRole('dialog')).not.toBeVisible({ timeout: 10_000 });
  });

  test('PDF download button visible for completed reports', async ({ page }) => {
    // RPT-001 is "completed" — should have PDF button
    const row = page.getByText('RPT-001').locator('..');
    await expect(row.getByRole('button', { name: /pdf/i })).toBeVisible();
  });

  test('Sign button visible for completed reports (approver role)', async ({ page }) => {
    // RPT-001 is "completed" and user has approver role — should have Sign button
    const row = page.getByText('RPT-001').locator('..');
    await expect(row.getByRole('button', { name: /sign/i })).toBeVisible();
  });

  test('Sign Report opens electronic signature dialog', async ({ page }) => {
    // Click Sign on RPT-001 row to open outer sign dialog
    const row = page.getByText('RPT-001').locator('..');
    await row.getByRole('button', { name: /^sign$/i }).click();

    // Outer dialog should appear with "Sign Report — RPT-001"
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByText(/sign report/i).first()).toBeVisible();

    // Inside the outer dialog, ReportSignature renders a "Sign Report" button
    // Click it to open the inner electronic signature dialog
    await page.getByRole('button', { name: /sign report/i }).click();

    // Inner signature dialog should appear
    await expect(page.getByText('Electronic Signature')).toBeVisible();

    // Signature meaning field
    await expect(page.getByLabel(/signature meaning/i)).toBeVisible();
  });

  test('submits electronic signature successfully', async ({ page }) => {
    // Click Sign on RPT-001 row
    const row = page.getByText('RPT-001').locator('..');
    await row.getByRole('button', { name: /^sign$/i }).click();
    await expect(page.getByRole('dialog').first()).toBeVisible();

    // Open inner signature dialog
    await page.getByRole('button', { name: /sign report/i }).click();
    await expect(page.getByText('Electronic Signature')).toBeVisible();

    // Submit signature — the "Sign" button inside the inner dialog
    const signButtons = page.getByRole('button', { name: /^sign$/i });
    await signButtons.last().click();

    // Inner dialog should close on success
    await expect(page.getByText('Electronic Signature')).not.toBeVisible({ timeout: 10_000 });
  });

  test('signed reports show signed status chip', async ({ page }) => {
    // RPT-002 has status "signed"
    await expect(page.getByText('signed').first()).toBeVisible();
  });
});

test.describe('Report management — reader role restrictions', () => {
  test('reader role cannot see Generate Report button', async ({ page }) => {
    // Set up reader user mocks BEFORE any navigation
    await page.route('**/api/v1/auth/me', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ success: true, data: MOCK_READER_USER }),
      }),
    );
    await page.route('**/api/v1/auth/login', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ success: true, data: MOCK_TOKEN }),
      }),
    );
    await page.route('**/api/v1/auth/refresh', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ success: true, data: { ...MOCK_TOKEN, access_token: 'refreshed-token' } }),
      }),
    );
    await mockAllApis(page);
    // Re-override /me after mockAllApis to ensure reader role
    await page.route('**/api/v1/auth/me', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ success: true, data: MOCK_READER_USER }),
      }),
    );

    await loginViaUI(page);
    await navigateVia(page, '/bioprocess/reports');
    await expect(page).toHaveURL(/\/bioprocess\/reports/);

    // Generate Report button should NOT be visible for reader role
    await expect(page.getByRole('button', { name: /generate report/i })).not.toBeVisible();
  });
});
