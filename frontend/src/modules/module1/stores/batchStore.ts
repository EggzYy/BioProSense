import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface BatchFilters {
  facility: string;
  product: string;
  dateRange: { start: string; end: string };
  showSynthetic: boolean;
}

export interface BatchStoreState {
  filters: BatchFilters;
  selectedBatchIds: string[];
  sortBy: string;
  sortOrder: 'asc' | 'desc';

  setFilter: <K extends keyof BatchFilters>(key: K, value: BatchFilters[K]) => void;
  resetFilters: () => void;
  setSort: (sortBy: string, sortOrder: 'asc' | 'desc') => void;
  toggleBatchSelection: (batchId: string) => void;
  clearSelection: () => void;
}

const defaultFilters: BatchFilters = {
  facility: '',
  product: '',
  dateRange: { start: '', end: '' },
  showSynthetic: true,
};

export const useBatchStore = create<BatchStoreState>()(
  persist(
    (set) => ({
      filters: { ...defaultFilters },
      selectedBatchIds: [],
      sortBy: 'start_date',
      sortOrder: 'desc',

      setFilter: (key, value) =>
        set((state) => ({
          filters: { ...state.filters, [key]: value },
        })),

      resetFilters: () =>
        set({ filters: { ...defaultFilters } }),

      setSort: (sortBy, sortOrder) =>
        set({ sortBy, sortOrder }),

      toggleBatchSelection: (batchId) =>
        set((state) => {
          const ids = state.selectedBatchIds;
          return {
            selectedBatchIds: ids.includes(batchId)
              ? ids.filter((id) => id !== batchId)
              : [...ids, batchId],
          };
        }),

      clearSelection: () =>
        set({ selectedBatchIds: [] }),
    }),
    {
      name: 'batch-filters',
      partialize: (state) => ({
        filters: state.filters,
        sortBy: state.sortBy,
        sortOrder: state.sortOrder,
      }),
    },
  ),
);
