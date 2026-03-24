import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { BatchFilters } from './BatchFilters';
import { useBatchStore } from '../stores/batchStore';

describe('BatchFilters', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    // Reset store to defaults before each test
    useBatchStore.getState().resetFilters();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('renders all filter inputs', () => {
    render(<BatchFilters />);

    expect(screen.getByLabelText('Filter by facility')).toBeInTheDocument();
    expect(screen.getByLabelText('Filter by product')).toBeInTheDocument();
    expect(screen.getByLabelText('Start date')).toBeInTheDocument();
    expect(screen.getByLabelText('End date')).toBeInTheDocument();
    expect(screen.getByRole('switch')).toBeInTheDocument();
    expect(screen.getByText('Show Synthetic')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /reset filters/i })).toBeInTheDocument();
  });

  it('debounces facility input before updating the store', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<BatchFilters />);

    const facilityInput = screen.getByLabelText('Filter by facility');
    await user.type(facilityInput, 'Plant-A');

    // Store should not be updated yet (debounce pending)
    expect(useBatchStore.getState().filters.facility).toBe('');

    // Advance past debounce delay
    await act(async () => {
      vi.advanceTimersByTime(350);
    });

    expect(useBatchStore.getState().filters.facility).toBe('Plant-A');
  });

  it('debounces product input before updating the store', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<BatchFilters />);

    const productInput = screen.getByLabelText('Filter by product');
    await user.type(productInput, 'mAb-A');

    expect(useBatchStore.getState().filters.product).toBe('');

    await act(async () => {
      vi.advanceTimersByTime(350);
    });

    expect(useBatchStore.getState().filters.product).toBe('mAb-A');
  });

  it('updates date range in the store immediately (no debounce)', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<BatchFilters />);

    const startDate = screen.getByLabelText('Start date');
    await user.type(startDate, '2024-01-01');

    // Date inputs update the store immediately
    expect(useBatchStore.getState().filters.dateRange.start).toBe('2024-01-01');
  });

  it('toggles showSynthetic in the store immediately', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<BatchFilters />);

    // Default is true
    expect(useBatchStore.getState().filters.showSynthetic).toBe(true);

    const toggle = screen.getByRole('switch');
    await user.click(toggle);

    expect(useBatchStore.getState().filters.showSynthetic).toBe(false);
  });

  it('resets all filters when Reset Filters is clicked', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<BatchFilters />);

    // Set some filters first via the store directly to avoid debounce race
    act(() => {
      useBatchStore.getState().setFilter('facility', 'Plant-B');
      useBatchStore.getState().setFilter('product', 'mAb-X');
      useBatchStore.getState().setFilter('dateRange', { start: '2024-01-01', end: '2024-12-31' });
      useBatchStore.getState().setFilter('showSynthetic', false);
    });

    // Click reset
    await user.click(screen.getByRole('button', { name: /reset filters/i }));

    // Advance timers to let any debounce effects settle
    await act(async () => {
      vi.advanceTimersByTime(350);
    });

    expect(useBatchStore.getState().filters.facility).toBe('');
    expect(useBatchStore.getState().filters.product).toBe('');
    expect(useBatchStore.getState().filters.dateRange).toEqual({ start: '', end: '' });
    expect(useBatchStore.getState().filters.showSynthetic).toBe(true);
  });
});
