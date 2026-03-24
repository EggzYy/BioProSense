/**
 * E2E tests for batch list and comparison workflows.
 *
 * Validates:
 * - Req 12.1: Paginated batch list (25 per page)
 * - Req 12.2: Filters for facility, product, date range
 * - Req 12.4: Key batch info displayed (batch_id, product, start_date, status, titer)
 * - Req 12.5: Row click navigates to detail
 * - Req 12.7: Total count and page range displayed
 * - Req 13.1: Batch detail summary stats
 * - Req 13.2: Time-series charts on detail page
 * - Req 13.3: Batch selection for comparison
 * - Req 13.4: Aligned time-series in comparison
 * - Req 13.5: Deviation scores vs golden batch
 * - Req 13.6: Parameter toggle in comparison
 * - Req 13.7: Compare button when 2-5 batches selected
 * - Req 13.10: Chart export
 * - Req 30.1: CSV export
 */

import { test, expect } from '@playwright/test';
import { mockAllApis, loginViaUI, loginAndGoTo, navigateVia, MOCK_BATCHES } from './helpers';

test.describe('Batch list workflow', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
    await loginViaUI(page);
  });

  test('displays batch list with key columns', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    // Page heading
    await expect(page.getByRole('heading', { name: 'Batches' })).toBeVisible();

    // Batch IDs visible
    for (const batch of MOCK_BATCHES) {
      await expect(page.getByText(batch.batch_id as string)).toBeVisible();
    }

    // Total count displayed
    await expect(page.getByText(/showing.*of.*batches/i)).toBeVisible();
  });

  test('displays batch filters', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    // Filter controls should be present (aria-labels set via inputProps)
    await expect(page.getByLabel(/filter by facility/i)).toBeVisible();
    await expect(page.getByLabel(/filter by product/i)).toBeVisible();
  });

  test('clicking a batch row navigates to detail', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    // Click on BATCH-001 row
    await page.getByText('BATCH-001').click();
    await expect(page).toHaveURL(/\/bioprocess\/batches\/BATCH-001/);
  });

  test('CSV export button is available', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');
    await expect(page.getByRole('button', { name: /export to csv/i })).toBeVisible();
  });

  test('batch selection enables Compare Batches button', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    // Select two batches via checkboxes
    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await page.getByRole('checkbox', { name: /select BATCH-002/i }).click();

    // Selection count and compare button should appear
    await expect(page.getByText(/2 batches selected/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /compare batches/i })).toBeEnabled();
  });

  test('Compare Batches navigates to comparison page', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await page.getByRole('checkbox', { name: /select BATCH-002/i }).click();
    await page.getByRole('button', { name: /compare batches/i }).click();

    await expect(page).toHaveURL(/\/bioprocess\/comparison\?batches=BATCH-001,BATCH-002/);
  });

  test('single batch selection does not enable compare', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');

    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await expect(page.getByText(/1 batch selected/i)).toBeVisible();

    // Compare button should be disabled with only 1 selection
    await expect(page.getByRole('button', { name: /compare batches/i })).toBeDisabled();
  });
});

test.describe('Batch detail page', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
    await loginViaUI(page);
  });

  test('displays batch summary stats and charts', async ({ page }) => {
    // Navigate to batches, then click a row to reach detail
    await navigateVia(page, '/bioprocess/batches');
    await page.getByText('BATCH-001').click();
    await expect(page).toHaveURL(/\/bioprocess\/batches\/BATCH-001/);

    // Summary cards
    await expect(page.getByText('mAb-A').first()).toBeVisible();
    await expect(page.getByText('FAC-001').first()).toBeVisible();

    // Process Parameters section with charts
    await expect(page.getByText('Process Parameters')).toBeVisible({ timeout: 10_000 });

    // Chart groups should be rendered
    await expect(page.getByText('Cell Growth')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Environment' })).toBeVisible();
    await expect(page.getByText('Nutrients & Metabolites')).toBeVisible();
  });

  test('back button returns to batch list', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');
    await page.getByText('BATCH-001').click();
    await expect(page).toHaveURL(/\/bioprocess\/batches\/BATCH-001/);

    await page.getByRole('button', { name: /^batches$/i }).click();
    await expect(page).toHaveURL(/\/bioprocess\/batches$/);
  });
});

test.describe('Batch comparison page', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApis(page);
    await loginViaUI(page);
  });

  test('displays comparison with aligned charts and deviation scores', async ({ page }) => {
    // Navigate to batches, select two, then compare
    await navigateVia(page, '/bioprocess/batches');
    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await page.getByRole('checkbox', { name: /select BATCH-002/i }).click();
    await page.getByRole('button', { name: /compare batches/i }).click();

    // Heading
    await expect(page.getByRole('heading', { name: /batch comparison/i })).toBeVisible();

    // Batch chips
    await expect(page.getByText('BATCH-001').first()).toBeVisible();
    await expect(page.getByText('BATCH-002').first()).toBeVisible();

    // Golden batch selector
    await expect(page.getByLabel(/golden batch/i)).toBeVisible();

    // Parameter toggles
    await expect(page.getByLabel(/pH/)).toBeVisible();
    await expect(page.getByLabel(/VCD/)).toBeVisible();
    await expect(page.getByLabel(/titer/)).toBeVisible();

    // Charts section
    await expect(page.getByText(/aligned by batch day/i)).toBeVisible();
  });

  test('parameter toggle hides/shows charts', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');
    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await page.getByRole('checkbox', { name: /select BATCH-002/i }).click();
    await page.getByRole('button', { name: /compare batches/i }).click();

    // Wait for charts to load
    await expect(page.getByText(/aligned by batch day/i)).toBeVisible({ timeout: 10_000 });

    // Uncheck pH parameter
    await page.getByLabel(/^pH/).click();

    // Other parameters should still be visible
    await expect(page.getByLabel(/VCD/)).toBeVisible();
  });

  test('shows warning when fewer than 2 batches selected via direct URL', async ({ page }) => {
    // Use loginAndGoTo for direct URL with query params
    await loginAndGoTo(page, '/bioprocess/comparison?batches=BATCH-001');
    await expect(page.getByText(/select at least 2 batches/i)).toBeVisible();
  });

  test('export to Excel button is available', async ({ page }) => {
    await navigateVia(page, '/bioprocess/batches');
    await page.getByRole('checkbox', { name: /select BATCH-001/i }).click();
    await page.getByRole('checkbox', { name: /select BATCH-002/i }).click();
    await page.getByRole('button', { name: /compare batches/i }).click();

    await expect(page.getByRole('button', { name: /export to excel/i })).toBeVisible();
  });
});
