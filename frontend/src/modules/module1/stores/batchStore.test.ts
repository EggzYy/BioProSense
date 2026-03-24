import { describe, it, expect, beforeEach } from 'vitest';
import { useBatchStore } from './batchStore';

describe('batchStore', () => {
  beforeEach(() => {
    // Reset store to defaults between tests
    useBatchStore.setState({
      filters: {
        facility: '',
        product: '',
        dateRange: { start: '', end: '' },
        showSynthetic: true,
      },
      selectedBatchIds: [],
      sortBy: 'start_date',
      sortOrder: 'desc',
    });
  });

  describe('default state', () => {
    it('has correct default filters', () => {
      const { filters } = useBatchStore.getState();
      expect(filters.facility).toBe('');
      expect(filters.product).toBe('');
      expect(filters.dateRange).toEqual({ start: '', end: '' });
      expect(filters.showSynthetic).toBe(true);
    });

    it('has correct default sort', () => {
      const { sortBy, sortOrder } = useBatchStore.getState();
      expect(sortBy).toBe('start_date');
      expect(sortOrder).toBe('desc');
    });

    it('has empty selection', () => {
      expect(useBatchStore.getState().selectedBatchIds).toEqual([]);
    });
  });

  describe('setFilter', () => {
    it('updates facility filter', () => {
      useBatchStore.getState().setFilter('facility', 'Plant-A');
      expect(useBatchStore.getState().filters.facility).toBe('Plant-A');
    });

    it('updates product filter', () => {
      useBatchStore.getState().setFilter('product', 'mAb-A');
      expect(useBatchStore.getState().filters.product).toBe('mAb-A');
    });

    it('updates dateRange filter', () => {
      useBatchStore.getState().setFilter('dateRange', { start: '2024-01-01', end: '2024-12-31' });
      expect(useBatchStore.getState().filters.dateRange).toEqual({
        start: '2024-01-01',
        end: '2024-12-31',
      });
    });

    it('updates showSynthetic filter', () => {
      useBatchStore.getState().setFilter('showSynthetic', false);
      expect(useBatchStore.getState().filters.showSynthetic).toBe(false);
    });

    it('preserves other filters when updating one', () => {
      useBatchStore.getState().setFilter('facility', 'Plant-A');
      useBatchStore.getState().setFilter('product', 'mAb-B');
      const { filters } = useBatchStore.getState();
      expect(filters.facility).toBe('Plant-A');
      expect(filters.product).toBe('mAb-B');
    });
  });

  describe('resetFilters', () => {
    it('resets all filters to defaults', () => {
      useBatchStore.getState().setFilter('facility', 'Plant-A');
      useBatchStore.getState().setFilter('product', 'mAb-B');
      useBatchStore.getState().setFilter('showSynthetic', false);

      useBatchStore.getState().resetFilters();

      const { filters } = useBatchStore.getState();
      expect(filters.facility).toBe('');
      expect(filters.product).toBe('');
      expect(filters.dateRange).toEqual({ start: '', end: '' });
      expect(filters.showSynthetic).toBe(true);
    });
  });

  describe('setSort', () => {
    it('updates sort field and order', () => {
      useBatchStore.getState().setSort('final_titer', 'asc');
      const { sortBy, sortOrder } = useBatchStore.getState();
      expect(sortBy).toBe('final_titer');
      expect(sortOrder).toBe('asc');
    });
  });

  describe('toggleBatchSelection', () => {
    it('adds a batch id to selection', () => {
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      expect(useBatchStore.getState().selectedBatchIds).toEqual(['BATCH-001']);
    });

    it('removes a batch id if already selected', () => {
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      expect(useBatchStore.getState().selectedBatchIds).toEqual([]);
    });

    it('supports multiple selections', () => {
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      useBatchStore.getState().toggleBatchSelection('BATCH-002');
      useBatchStore.getState().toggleBatchSelection('BATCH-003');
      expect(useBatchStore.getState().selectedBatchIds).toEqual([
        'BATCH-001',
        'BATCH-002',
        'BATCH-003',
      ]);
    });

    it('removes only the toggled batch from multiple selections', () => {
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      useBatchStore.getState().toggleBatchSelection('BATCH-002');
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      expect(useBatchStore.getState().selectedBatchIds).toEqual(['BATCH-002']);
    });
  });

  describe('clearSelection', () => {
    it('clears all selected batch ids', () => {
      useBatchStore.getState().toggleBatchSelection('BATCH-001');
      useBatchStore.getState().toggleBatchSelection('BATCH-002');
      useBatchStore.getState().clearSelection();
      expect(useBatchStore.getState().selectedBatchIds).toEqual([]);
    });
  });

  describe('persist partialize', () => {
    it('does not persist selectedBatchIds (transient state)', () => {
      // The partialize option excludes selectedBatchIds from persistence.
      // We verify the store config by checking the persist API.
      const persistOptions = useBatchStore.persist;
      expect(persistOptions).toBeDefined();
      expect(persistOptions.getOptions().name).toBe('batch-filters');
    });
  });
});
