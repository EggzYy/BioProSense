import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createElement, type ReactNode } from 'react';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import { useBatches } from './useBatches';

vi.mock('@/core/api/endpoints/batches', () => ({
  listBatches: vi.fn(),
}));

import { listBatches } from '@/core/api/endpoints/batches';

const mockListBatches = vi.mocked(listBatches);

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: queryClient }, children);
}

describe('useBatches', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('fetches batches with default params', async () => {
    mockListBatches.mockResolvedValueOnce({
      batches: [{ batch_id: 'B-001' } as Record<string, unknown>],
      meta: { total: 1, page: 1, limit: 25 },
    });

    const { result } = renderHook(() => useBatches(), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(mockListBatches).toHaveBeenCalledWith({});
    expect(result.current.data?.batches).toHaveLength(1);
    expect(result.current.data?.meta.total).toBe(1);
  });

  it('passes filter params to listBatches', async () => {
    mockListBatches.mockResolvedValueOnce({
      batches: [],
      meta: { total: 0, page: 1, limit: 25 },
    });

    const filters = { facility: 'Plant-A', page: 2 };
    const { result } = renderHook(() => useBatches(filters), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mockListBatches).toHaveBeenCalledWith(filters);
  });

  it('exposes loading and error states', async () => {
    mockListBatches.mockRejectedValueOnce(new Error('Network error'));

    const { result } = renderHook(() => useBatches(), {
      wrapper: createWrapper(),
    });

    // Initially loading
    expect(result.current.isLoading).toBe(true);

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeDefined();
  });

  it('provides a refetch function', async () => {
    mockListBatches.mockResolvedValue({
      batches: [],
      meta: { total: 0, page: 1, limit: 25 },
    });

    const { result } = renderHook(() => useBatches(), {
      wrapper: createWrapper(),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(typeof result.current.refetch).toBe('function');
  });
});
