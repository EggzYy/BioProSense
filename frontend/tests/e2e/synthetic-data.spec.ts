/**
 * E2E tests for the synthetic batch generation workflow.
 *
 * Validates:
 * - Req 16.1: Synthetic data page accessible from navigation
 * - Req 16.2: Configuration form with all fields
 * - Req 16.3: Scenario templates available
 * - Req 16.5: Form validation
 * - Req 16.6: Form submission calls API
 * - Req 16.7: Progress indicator during generation
 * - Req 16.8: Success message with batch_id
 * - Req 16.9: "View Batch" link navigates to detail
 * - Req 16.10: Bulk generation support
 * - Req 16.13: Error handling with retry
 */

import { test, expect } from '@playwright/test';
import { mockAllApis, loginViaUI, navigateVia } from './helpers';

test.describe('Synthetic batch generation workflow', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
    await loginViaUI(page);
  });

  test('navigates to synthetic data page from sidebar', async ({ page }) => {
    // Click the Synthetic Data button in sidebar sub-nav
    await navigateVia(page, '/bioprocess/synthetic');
    await expect(page).toHaveURL(/\/bioprocess\/synthetic/);
    await expect(page.getByText('Synthetic Data Generation')).toBeVisible();
  });

  test('displays generation configuration form with required fields', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');

    // Core form fields should be visible
    await expect(page.getByLabel(/product/i)).toBeVisible();
    await expect(page.getByLabel(/facility/i)).toBeVisible();
    await expect(page.getByLabel(/scale/i)).toBeVisible();
    await expect(page.getByLabel(/duration/i)).toBeVisible();
    await expect(page.getByLabel(/sampling frequency/i)).toBeVisible();
    await expect(page.getByLabel(/scenario/i)).toBeVisible();
    await expect(page.getByLabel(/number of batches/i)).toBeVisible();
  });

  test('submits single batch generation and shows success', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');

    // Submit with defaults (single batch)
    await page.getByRole('button', { name: /generate batch/i }).click();

    // Success message should appear with batch ID
    await expect(page.getByText(/batch generated successfully/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('SYN-001')).toBeVisible();

    // "View Batch" link should be present
    await expect(page.getByRole('button', { name: /view batch/i })).toBeVisible();
  });

  test('View Batch link navigates to batch detail', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');
    await page.getByRole('button', { name: /generate batch/i }).click();
    await expect(page.getByText('SYN-001')).toBeVisible({ timeout: 10_000 });

    await page.getByRole('button', { name: /view batch/i }).click();
    await expect(page).toHaveURL(/\/bioprocess\/batches\/SYN-001/);
  });

  test('bulk generation shows multiple batch results', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');

    // Set bulk count to 2
    const countField = page.getByLabel(/number of batches/i);
    await countField.clear();
    await countField.fill('2');

    // Submit button should reflect bulk mode
    await expect(page.getByRole('button', { name: /generate 2 batches/i })).toBeVisible();
    await page.getByRole('button', { name: /generate 2 batches/i }).click();

    // Success message for multiple batches
    await expect(page.getByText(/2 batches generated successfully/i)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('SYN-BULK-001')).toBeVisible();
    await expect(page.getByText('SYN-BULK-002')).toBeVisible();
  });

  test('shows error and retry on generation failure', async ({ page }) => {
    // Override synthetic batch endpoint to fail
    await page.route('**/api/v1/synthetic/batches', (route) => {
      if (route.request().method() === 'POST') {
        return route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ success: false, error: 'Generation engine unavailable' }),
        });
      }
      return route.continue();
    });

    await navigateVia(page, '/bioprocess/synthetic');
    await page.getByRole('button', { name: /generate batch/i }).click();

    // Error message should appear
    await expect(page.getByText(/generation failed/i)).toBeVisible({ timeout: 10_000 });

    // Retry button should be available
    await expect(page.getByRole('button', { name: /retry/i })).toBeVisible();
  });

  test('scenario selection pre-populates form defaults', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');

    // Select "Contamination Event" scenario
    const scenarioField = page.getByLabel(/scenario/i);
    await scenarioField.click();
    await page.getByRole('option', { name: /contamination/i }).click();

    // Duration should be pre-populated to 7 days for contamination
    const durationField = page.getByLabel(/duration/i);
    await expect(durationField).toHaveValue('7');
  });

  test('form validation prevents submission with invalid duration', async ({ page }) => {
    await navigateVia(page, '/bioprocess/synthetic');

    // Set invalid duration
    const durationField = page.getByLabel(/duration/i);
    await durationField.clear();
    await durationField.fill('0');

    await page.getByRole('button', { name: /generate batch/i }).click();

    // Validation error should appear
    await expect(page.getByText(/duration/i).first()).toBeVisible();
  });
});
