import { renderHook, act } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { usePagination } from './usePagination';

describe('usePagination', () => {
  it('initializes with default values', () => {
    const { result } = renderHook(() => usePagination());
    expect(result.current.page).toBe(0);
    expect(result.current.rowsPerPage).toBe(25);
    expect(result.current.total).toBe(0);
    expect(result.current.pageCount).toBe(0);
    expect(result.current.offset).toBe(0);
  });

  it('accepts a custom initial rowsPerPage', () => {
    const { result } = renderHook(() => usePagination(10));
    expect(result.current.rowsPerPage).toBe(10);
  });

  it('computes pageCount correctly', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(100);
    });
    expect(result.current.pageCount).toBe(4);

    act(() => {
      result.current.setTotal(101);
    });
    expect(result.current.pageCount).toBe(5);
  });

  it('computes offset from page and rowsPerPage', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(100);
    });
    act(() => {
      result.current.setPage(2);
    });

    expect(result.current.offset).toBe(50);
  });

  it('navigates with goToNext and goToPrev', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(100);
    });

    act(() => {
      result.current.goToNext();
    });
    expect(result.current.page).toBe(1);
    expect(result.current.hasPrev).toBe(true);

    act(() => {
      result.current.goToPrev();
    });
    expect(result.current.page).toBe(0);
    expect(result.current.hasPrev).toBe(false);
  });

  it('goToFirst and goToLast navigate to boundaries', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(100);
    });
    act(() => {
      result.current.goToLast();
    });
    expect(result.current.page).toBe(3);
    expect(result.current.hasNext).toBe(false);

    act(() => {
      result.current.goToFirst();
    });
    expect(result.current.page).toBe(0);
  });

  it('clamps page to valid range', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(50);
    });

    // Try to go beyond last page
    act(() => {
      result.current.setPage(99);
    });
    expect(result.current.page).toBe(1);

    // Try negative page
    act(() => {
      result.current.setPage(-5);
    });
    expect(result.current.page).toBe(0);
  });

  it('resets page to 0 when rowsPerPage changes', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(100);
    });
    act(() => {
      result.current.setPage(2);
    });
    expect(result.current.page).toBe(2);

    act(() => {
      result.current.setRowsPerPage(50);
    });
    expect(result.current.page).toBe(0);
    expect(result.current.rowsPerPage).toBe(50);
  });

  it('goToNext does not exceed last page', () => {
    const { result } = renderHook(() => usePagination(25));

    act(() => {
      result.current.setTotal(50);
    });
    act(() => {
      result.current.goToLast();
    });
    act(() => {
      result.current.goToNext();
    });
    expect(result.current.page).toBe(1);
  });
});
